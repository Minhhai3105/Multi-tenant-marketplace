import re
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password, require_platform_admin
from app.db import get_db
from app.entitlements import resolve_tenant_features
from app.models import Feature, Plan, PlanFeature, Tenant, TenantFeature, User
from app.security import invalidate_tenant_origin_cache, parse_origins

router = APIRouter(
    prefix="/api/admin",
    tags=["Platform Admin"],
    dependencies=[Depends(require_platform_admin)],
)


class CreateTenantRequest(BaseModel):
    slug: str
    name: str
    plan_code: str = "free"
    allowed_origins: list[str] = []


class UpdateTenantRequest(BaseModel):
    plan_code: str | None = None
    is_active: bool | None = None
    allowed_origins: list[str] | None = None


class AdminTenantFeatureUpdate(BaseModel):
    is_addon_purchased: bool | None = None
    is_enabled: bool | None = None


class UpdateGlobalFeatureRequest(BaseModel):
    global_enabled: bool | None = None
    addon_price_vnd: int | None = None


@router.get("/overview")
def admin_overview(db: Session = Depends(get_db)) -> dict:
    plans = {p.id: p for p in db.scalars(select(Plan).order_by(Plan.price_vnd)).all()}
    features = db.scalars(select(Feature).order_by(Feature.id)).all()
    tenants = db.scalars(select(Tenant).order_by(Tenant.created_at_utc, Tenant.name)).all()

    plan_feature_counts: dict[int, int] = {}
    for pf in db.scalars(select(PlanFeature)).all():
        plan_feature_counts[pf.plan_id] = plan_feature_counts.get(pf.plan_id, 0) + 1

    tenant_summaries = []
    total_mrr_vnd = 0
    for tenant in tenants:
        resolved = resolve_tenant_features(db, tenant)
        entitled_count = sum(1 for item in resolved if item["is_entitled"])
        active_count = sum(1 for item in resolved if item["effective_active"])
        addon_count = sum(1 for item in resolved if item["is_addon_purchased"])
        addon_revenue = sum(
            item["addon_price_vnd"]
            for item in resolved
            if item["is_addon_purchased"] and not item["in_plan"]
        )
        plan = plans[tenant.plan_id]
        monthly_vnd = (plan.price_vnd + addon_revenue) if tenant.is_active else 0
        total_mrr_vnd += monthly_vnd
        tenant_summaries.append(
            {
                "id": str(tenant.id),
                "slug": tenant.slug,
                "name": tenant.name,
                "is_active": tenant.is_active,
                "allowed_origins": parse_origins(tenant.allowed_origins),
                "plan_code": plan.code,
                "plan_name": plan.name,
                "entitled_count": entitled_count,
                "active_count": active_count,
                "addon_count": addon_count,
                "monthly_vnd": monthly_vnd,
            }
        )

    return {
        "stats": {
            "total_tenants": len(tenants),
            "active_tenants": sum(1 for t in tenants if t.is_active),
            "total_features": len(features),
            "globally_disabled_features": sum(1 for f in features if not f.global_enabled),
            "total_mrr_vnd": total_mrr_vnd,
        },
        "plans": [
            {
                "code": p.code,
                "name": p.name,
                "price_vnd": p.price_vnd,
                "description": p.description,
                "feature_count": plan_feature_counts.get(p.id, 0),
            }
            for p in plans.values()
        ],
        "tenants": tenant_summaries,
    }


@router.post("/tenants", status_code=status.HTTP_201_CREATED)
def create_tenant(body: CreateTenantRequest, db: Session = Depends(get_db)) -> dict:
    slug = body.slug.strip().lower()
    if not re.fullmatch(r"[a-z0-9-]{2,40}", slug):
        raise HTTPException(
            status_code=400, detail="Slug chỉ được chứa chữ thường, số và dấu gạch ngang"
        )
    if db.scalar(select(Tenant).where(Tenant.slug == slug)) is not None:
        raise HTTPException(status_code=409, detail=f"Tenant slug '{slug}' đã tồn tại")

    plan = db.scalar(select(Plan).where(Plan.code == body.plan_code.strip().lower()))
    if plan is None:
        raise HTTPException(status_code=400, detail="Gói không hợp lệ (free, medium, pro)")

    try:
        validated_origins = parse_origins(body.allowed_origins)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    tenant = Tenant(
        slug=slug,
        name=body.name.strip(),
        plan_id=plan.id,
        is_active=True,
        allowed_origins=",".join(validated_origins),
    )
    db.add(tenant)
    db.flush()

    admin_email = f"admin@{slug}.local"
    db.add(
        User(
            email=admin_email,
            name=f"Admin {tenant.name}",
            password_hash=hash_password("demo1234"),
            is_platform_admin=False,
            tenant_id=tenant.id,
            role="tenant_admin",
        )
    )
    db.commit()
    invalidate_tenant_origin_cache()
    return {
        "id": str(tenant.id),
        "slug": tenant.slug,
        "name": tenant.name,
        "plan_code": plan.code,
        "allowed_origins": validated_origins,
        "admin_email": admin_email,
        "default_password": "demo1234",
    }


@router.patch("/tenants/{tenant_id}")
def update_tenant(
    tenant_id: UUID, body: UpdateTenantRequest, db: Session = Depends(get_db)
) -> dict:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")

    if body.plan_code is not None:
        plan = db.scalar(select(Plan).where(Plan.code == body.plan_code.strip().lower()))
        if plan is None:
            raise HTTPException(status_code=400, detail="Invalid plan code")
        tenant.plan_id = plan.id
    if body.is_active is not None:
        tenant.is_active = body.is_active
    if body.allowed_origins is not None:
        try:
            validated_origins = parse_origins(body.allowed_origins)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        tenant.allowed_origins = ",".join(validated_origins)

    db.commit()
    invalidate_tenant_origin_cache()
    plan = db.get(Plan, tenant.plan_id)
    return {
        "id": str(tenant.id),
        "slug": tenant.slug,
        "name": tenant.name,
        "is_active": tenant.is_active,
        "allowed_origins": parse_origins(tenant.allowed_origins),
        "plan_code": plan.code if plan else None,
    }


@router.get("/tenants/{tenant_id}/features")
def get_tenant_feature_matrix(tenant_id: UUID, db: Session = Depends(get_db)) -> dict:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    plan = db.get(Plan, tenant.plan_id)
    return {
        "tenant": {
            "id": str(tenant.id),
            "slug": tenant.slug,
            "name": tenant.name,
            "is_active": tenant.is_active,
            "plan_code": plan.code if plan else None,
            "plan_name": plan.name if plan else None,
        },
        "features": resolve_tenant_features(db, tenant),
    }


@router.put("/tenants/{tenant_id}/features/{feature_code}")
def admin_update_tenant_feature(
    tenant_id: UUID,
    feature_code: str,
    body: AdminTenantFeatureUpdate,
    db: Session = Depends(get_db),
) -> dict:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    feature = db.scalar(select(Feature).where(Feature.code == feature_code))
    if feature is None:
        raise HTTPException(status_code=404, detail="Feature not found")

    tf = db.scalar(
        select(TenantFeature).where(
            TenantFeature.tenant_id == tenant.id,
            TenantFeature.feature_id == feature.id,
        )
    )
    if tf is None:
        tf = TenantFeature(
            tenant_id=tenant.id,
            feature_id=feature.id,
            is_addon_purchased=bool(body.is_addon_purchased),
            is_enabled=True if body.is_enabled is None else body.is_enabled,
        )
        db.add(tf)
    else:
        if body.is_addon_purchased is not None:
            tf.is_addon_purchased = body.is_addon_purchased
            if body.is_addon_purchased and body.is_enabled is None:
                tf.is_enabled = True
        if body.is_enabled is not None:
            tf.is_enabled = body.is_enabled

    db.commit()
    resolved = next(
        item
        for item in resolve_tenant_features(db, tenant)
        if item["code"] == feature_code
    )
    return resolved


@router.get("/features")
def list_global_features(db: Session = Depends(get_db)) -> list[dict]:
    features = db.scalars(select(Feature).order_by(Feature.id)).all()
    tenants = db.scalars(select(Tenant)).all()

    entitled_counts: dict[str, int] = {f.code: 0 for f in features}
    active_counts: dict[str, int] = {f.code: 0 for f in features}
    for tenant in tenants:
        for item in resolve_tenant_features(db, tenant):
            if item["is_entitled"]:
                entitled_counts[item["code"]] += 1
            if item["effective_active"]:
                active_counts[item["code"]] += 1

    return [
        {
            "id": f.id,
            "code": f.code,
            "name": f.name,
            "category": f.category,
            "description": f.description,
            "addon_price_vnd": f.addon_price_vnd,
            "is_live_module": f.is_live_module,
            "global_enabled": f.global_enabled,
            "entitled_tenants": entitled_counts[f.code],
            "active_tenants": active_counts[f.code],
        }
        for f in features
    ]


@router.patch("/features/{feature_code}")
def update_global_feature(
    feature_code: str,
    body: UpdateGlobalFeatureRequest,
    db: Session = Depends(get_db),
) -> dict:
    feature = db.scalar(select(Feature).where(Feature.code == feature_code))
    if feature is None:
        raise HTTPException(status_code=404, detail="Feature not found")

    if body.global_enabled is not None:
        feature.global_enabled = body.global_enabled
    if body.addon_price_vnd is not None:
        feature.addon_price_vnd = max(0, body.addon_price_vnd)

    db.commit()
    return {
        "code": feature.code,
        "name": feature.name,
        "global_enabled": feature.global_enabled,
        "addon_price_vnd": feature.addon_price_vnd,
    }
