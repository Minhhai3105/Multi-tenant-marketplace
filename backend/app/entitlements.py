"""Core Multi-Tenant Entitlement Engine.

Computes for any (Tenant, Feature) pair:
  effective_active = feature.global_enabled
                     AND (feature in tenant.plan OR tenant bought feature as add-on)
                     AND tenant_toggle.is_enabled
"""

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Feature, Plan, PlanFeature, Tenant, TenantFeature


def resolve_tenant_features(db: Session, tenant: Tenant) -> list[dict[str, Any]]:
    features = db.scalars(select(Feature).order_by(Feature.id)).all()
    plan_feature_ids = set(
        db.scalars(
            select(PlanFeature.feature_id).where(PlanFeature.plan_id == tenant.plan_id)
        ).all()
    )
    overrides = {
        row.feature_id: row
        for row in db.scalars(
            select(TenantFeature).where(TenantFeature.tenant_id == tenant.id)
        ).all()
    }

    # Pre-map minimum plan code for UI display (Free < Medium < Pro)
    plans_by_id = {
        p.id: p.code for p in db.scalars(select(Plan).order_by(Plan.price_vnd)).all()
    }
    feature_plans: dict[int, list[str]] = {}
    for pf in db.scalars(select(PlanFeature)).all():
        feature_plans.setdefault(pf.feature_id, []).append(plans_by_id.get(pf.plan_id, ""))

    resolved: list[dict[str, Any]] = []
    for feat in features:
        in_plan = feat.id in plan_feature_ids
        tf = overrides.get(feat.id)
        is_addon_purchased = bool(tf and tf.is_addon_purchased)
        is_entitled = in_plan or is_addon_purchased
        is_enabled = tf.is_enabled if tf is not None else in_plan

        effective_active = bool(feat.global_enabled and is_entitled and is_enabled)
        if not feat.global_enabled:
            inactive_reason = "globally_disabled"
        elif not is_entitled:
            inactive_reason = "not_entitled"
        elif not is_enabled:
            inactive_reason = "disabled_by_tenant"
        else:
            inactive_reason = None

        included_in = sorted(
            feature_plans.get(feat.id, []),
            key=lambda code: {"free": 0, "medium": 1, "pro": 2}.get(code, 9),
        )
        resolved.append(
            {
                "id": feat.id,
                "code": feat.code,
                "name": feat.name,
                "category": feat.category,
                "description": feat.description,
                "addon_price_vnd": feat.addon_price_vnd,
                "is_live_module": feat.is_live_module,
                "global_enabled": feat.global_enabled,
                "min_plan": included_in[0] if included_in else "addon_only",
                "in_plan": in_plan,
                "is_addon_purchased": is_addon_purchased,
                "is_entitled": is_entitled,
                "is_enabled": is_enabled if is_entitled else False,
                "effective_active": effective_active,
                "inactive_reason": inactive_reason,
            }
        )
    return resolved


def check_feature_access(db: Session, tenant: Tenant, feature_code: str) -> None:
    """Enforce feature entitlement at the backend API boundary (403 Forbidden)."""
    feature = db.scalar(select(Feature).where(Feature.code == feature_code))
    if feature is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "FEATURE_UNKNOWN",
                "feature": feature_code,
                "message": f"Feature '{feature_code}' is not registered.",
            },
        )
    if not feature.global_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "FEATURE_GLOBALLY_DISABLED",
                "feature": feature_code,
                "message": f"Feature '{feature.name}' is disabled globally by Platform Admin.",
            },
        )

    in_plan = (
        db.scalar(
            select(PlanFeature.feature_id).where(
                PlanFeature.plan_id == tenant.plan_id,
                PlanFeature.feature_id == feature.id,
            )
        )
        is not None
    )
    tf = db.scalar(
        select(TenantFeature).where(
            TenantFeature.tenant_id == tenant.id,
            TenantFeature.feature_id == feature.id,
        )
    )
    is_addon = bool(tf and tf.is_addon_purchased)
    if not (in_plan or is_addon):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "FEATURE_NOT_ENTITLED",
                "feature": feature_code,
                "message": f"Tenant '{tenant.name}' has not purchased '{feature.name}'.",
            },
        )
    if tf is not None and not tf.is_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "FEATURE_DISABLED",
                "feature": feature_code,
                "message": f"Feature '{feature.name}' is currently turned OFF for '{tenant.name}'.",
            },
        )
