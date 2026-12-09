"""Automated tests proving PostgreSQL Row-Level Security (RLS) and Multi-Tenant Feature Gates."""

import unittest

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.auth import create_access_token
from app.db import (
    Base,
    apply_rls_policies,
    clear_tenant_context,
    engine,
    set_tenant_context,
)
from app.entitlements import check_feature_access, resolve_tenant_features
from app.main import app
from app.models import Feature, Plan, Tenant, TenantFeature, User, WorkspaceItem
from app.security import invalidate_tenant_origin_cache, parse_origins
from app.seed import seed_database


class MultiTenantMarketplaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Base.metadata.create_all(bind=engine)
        apply_rls_policies()
        with Session(engine) as db:
            seed_database(db)

    def setUp(self) -> None:
        self.connection = engine.connect()
        self.transaction = self.connection.begin()
        self.db = Session(
            bind=self.connection, join_transaction_mode="create_savepoint"
        )

    def tearDown(self) -> None:
        self.db.close()
        self.transaction.rollback()
        self.connection.close()

    def _tenant(self, slug: str) -> Tenant:
        tenant = self.db.scalar(select(Tenant).where(Tenant.slug == slug))
        self.assertIsNotNone(tenant)
        return tenant

    def test_seed_has_3_plans_100_features_and_4_demo_tenants(self) -> None:
        plans = self.db.scalars(select(Plan)).all()
        features = self.db.scalars(select(Feature)).all()
        self.assertEqual({p.code for p in plans}, {"free", "medium", "pro"})
        self.assertEqual(len(features), 100)

        counts = {
            slug: sum(
                1 for item in resolve_tenant_features(self.db, self._tenant(slug)) if item["is_entitled"]
            )
            for slug in ("fpt", "vnpt", "viettel", "mobifone")
        }
        self.assertEqual(counts, {"fpt": 50, "vnpt": 20, "viettel": 10, "mobifone": 25})

    def test_postgresql_rls_isolates_rows_even_without_where_clause(self) -> None:
        fpt = self._tenant("fpt")
        vnpt = self._tenant("vnpt")

        # 1) Fail-closed: with no tenant context set, raw SELECT returns 0 rows
        clear_tenant_context(self.db)
        rows_without_ctx = self.db.execute(
            text("SELECT tenant_id, title FROM workspace_items")
        ).all()
        self.assertEqual(len(rows_without_ctx), 0)

        # 2) FPT context: raw SELECT without WHERE sees ONLY FPT rows
        set_tenant_context(self.db, fpt.id)
        fpt_rows = self.db.execute(
            text("SELECT tenant_id, title FROM workspace_items")
        ).all()
        self.assertGreater(len(fpt_rows), 0)
        self.assertTrue(all(row[0] == fpt.id for row in fpt_rows))

        # 3) VNPT context: raw SELECT without WHERE sees ONLY VNPT rows
        set_tenant_context(self.db, vnpt.id)
        vnpt_rows = self.db.execute(
            text("SELECT tenant_id, title FROM workspace_items")
        ).all()
        self.assertGreater(len(vnpt_rows), 0)
        self.assertTrue(all(row[0] == vnpt.id for row in vnpt_rows))

        # 4) Cross-tenant write blocked by PostgreSQL RLS WITH CHECK policy
        set_tenant_context(self.db, fpt.id)
        with self.assertRaises(ProgrammingError):
            self.db.add(
                WorkspaceItem(
                    tenant_id=vnpt.id,
                    module="tasks",
                    title="Attempted cross-tenant injection",
                    details="Must be rejected by PostgreSQL RLS",
                    status="open",
                )
            )
            self.db.flush()

    def test_feature_gate_enforces_plan_and_marketplace_addon(self) -> None:
        vnpt = self._tenant("vnpt")
        csv_feat = self.db.scalar(select(Feature).where(Feature.code == "reports.export_csv"))
        self.assertIsNotNone(csv_feat)

        # VNPT is on Medium -> does not own reports.export_csv
        with self.assertRaises(HTTPException) as ctx:
            check_feature_access(self.db, vnpt, "reports.export_csv")
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.detail["code"], "FEATURE_NOT_ENTITLED")

        # VNPT buys reports.export_csv add-on on Marketplace
        self.db.add(
            TenantFeature(
                tenant_id=vnpt.id,
                feature_id=csv_feat.id,
                is_addon_purchased=True,
                is_enabled=True,
            )
        )
        self.db.flush()
        check_feature_access(self.db, vnpt, "reports.export_csv")

    def test_tenant_toggle_turns_off_feature_without_losing_entitlement(self) -> None:
        fpt = self._tenant("fpt")
        crm_feat = self.db.scalar(select(Feature).where(Feature.code == "crm.contacts"))
        self.assertIsNotNone(crm_feat)

        # Initially active in FPT's Pro plan
        check_feature_access(self.db, fpt, "crm.contacts")

        # FPT Admin toggles crm.contacts OFF
        self.db.add(
            TenantFeature(
                tenant_id=fpt.id,
                feature_id=crm_feat.id,
                is_addon_purchased=False,
                is_enabled=False,
            )
        )
        self.db.flush()

        resolved = next(
            f for f in resolve_tenant_features(self.db, fpt) if f["code"] == "crm.contacts"
        )
        self.assertTrue(resolved["is_entitled"])
        self.assertFalse(resolved["is_enabled"])
        self.assertFalse(resolved["effective_active"])

        with self.assertRaises(HTTPException) as ctx:
            check_feature_access(self.db, fpt, "crm.contacts")
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.detail["code"], "FEATURE_DISABLED")

    def test_global_kill_switch_blocks_all_tenants_immediately(self) -> None:
        fpt = self._tenant("fpt")
        vnpt = self._tenant("vnpt")
        crm_feat = self.db.scalar(select(Feature).where(Feature.code == "crm.contacts"))
        self.assertIsNotNone(crm_feat)

        # Both FPT and VNPT can access crm.contacts before kill-switch
        check_feature_access(self.db, fpt, "crm.contacts")
        check_feature_access(self.db, vnpt, "crm.contacts")

        # Platform Admin flips Global Kill-Switch OFF
        crm_feat.global_enabled = False
        self.db.flush()

        for tenant in (fpt, vnpt):
            with self.assertRaises(HTTPException) as ctx:
                check_feature_access(self.db, tenant, "crm.contacts")
            self.assertEqual(ctx.exception.status_code, 403)
            self.assertEqual(ctx.exception.detail["code"], "FEATURE_GLOBALLY_DISABLED")


class SecurityAndTenantOriginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Base.metadata.create_all(bind=engine)
        apply_rls_policies()
        with Session(engine) as db:
            seed_database(db)
        invalidate_tenant_origin_cache()
        cls.client = TestClient(app)

    def _token_for(self, email: str) -> str:
        with Session(engine) as db:
            user = db.scalar(select(User).where(User.email == email))
            assert user is not None
            return create_access_token(user)

    def test_origin_validator_rejects_wildcards_and_invalid_urls(self) -> None:
        self.assertEqual(
            parse_origins("https://FPT.example.com/, http://localhost:5174"),
            ["https://fpt.example.com", "http://localhost:5174"],
        )
        for bad in ("*", "https://*.example.com", "ftp://evil.local", "https://a.com/path", "not-a-url"):
            with self.assertRaises(ValueError):
                parse_origins(bad)

    def test_cors_allows_tenant_origin_and_sets_security_headers(self) -> None:
        # Preflight OPTIONS for FPT's own custom origin
        preflight = self.client.options(
            "/api/workspace/tasks",
            headers={
                "Origin": "https://fpt.marketplace.local",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Authorization, Content-Type",
            },
        )
        self.assertEqual(preflight.status_code, 204)
        self.assertEqual(
            preflight.headers.get("access-control-allow-origin"),
            "https://fpt.marketplace.local",
        )
        self.assertIn("Origin", preflight.headers.get("vary", ""))
        self.assertNotIn("*", preflight.headers.get("access-control-allow-methods", ""))
        self.assertNotIn("*", preflight.headers.get("access-control-allow-headers", ""))
        self.assertEqual(preflight.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(preflight.headers.get("x-frame-options"), "DENY")

        # Actual GET request with FPT JWT from FPT's own origin
        fpt_token = self._token_for("admin@fpt.local")
        resp = self.client.get(
            "/api/workspace/tasks",
            headers={
                "Authorization": f"Bearer {fpt_token}",
                "Origin": "https://fpt.marketplace.local",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            resp.headers.get("access-control-allow-origin"),
            "https://fpt.marketplace.local",
        )
        self.assertEqual(resp.headers.get("cache-control"), "no-store")

    def test_cors_blocks_unknown_attacker_origin_and_disallowed_headers(self) -> None:
        evil_preflight = self.client.options(
            "/api/workspace/tasks",
            headers={
                "Origin": "https://evil-attacker.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(evil_preflight.status_code, 403)
        self.assertIsNone(evil_preflight.headers.get("access-control-allow-origin"))

        bad_header_preflight = self.client.options(
            "/api/workspace/tasks",
            headers={
                "Origin": "https://fpt.marketplace.local",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "X-Injected-Header",
            },
        )
        self.assertEqual(bad_header_preflight.status_code, 403)

    def test_cross_tenant_origin_spoofing_is_blocked_with_403(self) -> None:
        # FPT's JWT sent from VNPT's origin MUST be rejected even though VNPT's origin is valid for VNPT!
        fpt_token = self._token_for("admin@fpt.local")
        resp = self.client.get(
            "/api/workspace/tasks",
            headers={
                "Authorization": f"Bearer {fpt_token}",
                "Origin": "https://vnpt.marketplace.local",
            },
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()["detail"]["code"], "TENANT_ORIGIN_FORBIDDEN")

    def test_admin_can_dynamically_update_tenant_allowed_origins(self) -> None:
        admin_token = self._token_for("admin@platform.local")
        vnpt_token = self._token_for("admin@vnpt.local")

        with Session(engine) as db:
            vnpt = db.scalar(select(Tenant).where(Tenant.slug == "vnpt"))
            assert vnpt is not None
            vnpt_id = str(vnpt.id)
            original_origins = parse_origins(vnpt.allowed_origins)

        custom_origin = "https://portal.vnpt-enterprise.vn"
        try:
            # Before admin adds the origin -> blocked
            before = self.client.get(
                "/api/workspace/tasks",
                headers={"Authorization": f"Bearer {vnpt_token}", "Origin": custom_origin},
            )
            self.assertEqual(before.status_code, 403)

            # Platform Admin adds custom_origin for VNPT (and invalidates cache)
            patch_resp = self.client.patch(
                f"/api/admin/tenants/{vnpt_id}",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"allowed_origins": [*original_origins, custom_origin]},
            )
            self.assertEqual(patch_resp.status_code, 200)
            self.assertIn(custom_origin, patch_resp.json()["allowed_origins"])

            # Immediately authorized without restarting server
            after = self.client.get(
                "/api/workspace/tasks",
                headers={"Authorization": f"Bearer {vnpt_token}", "Origin": custom_origin},
            )
            self.assertEqual(after.status_code, 200)
            self.assertEqual(after.headers.get("access-control-allow-origin"), custom_origin)
        finally:
            self.client.patch(
                f"/api/admin/tenants/{vnpt_id}",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"allowed_origins": original_origins},
            )


if __name__ == "__main__":
    unittest.main()
