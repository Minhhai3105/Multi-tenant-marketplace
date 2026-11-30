from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_tenant_context
from app.db import get_db
from app.entitlements import resolve_tenant_features
from app.models import Feature, Plan, PlanFeature, Tenant, TenantFeature, User

router = APIRouter(prefix="/api/marketplace", tags=["Tenant Marketplace"])


class ChangePlanRequest(BaseModel):
    plan_code: str


class ToggleFeatureRequest(BaseModel):
    is_enabled: bool


@router.get("")
def get_marketplace(
    ctx: tuple[User, Tenant] = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    _, tenant = ctx
    plans = db.scalars(select(Plan).order_by(Plan.price_vnd)).all()
    plan_counts: dict[int, int] = {}
    for pf in db.scalars(select(PlanFeature)).all():
        plan_counts[pf.plan_id] = plan_counts.get(pf.plan_id, 0) + 1

    current_plan = db.get(Plan, tenant.plan_id)
    features = resolve_tenant_features(db, tenant)
    return {
        "tenant": {
            "id": str(tenant.id),
            "slug": tenant.slug,
            "name": tenant.name,
            "plan_code": current_plan.code if current_plan else None,
            "plan_name": current_plan.name if current_plan else None,
            "entitled_count": sum(1 for f in features if f["is_entitled"]),
            "active_count": sum(1 for f in features if f["effective_active"]),
            "addon_count": sum(1 for f in features if f["is_addon_purchased"]),
        },
        "plans": [
            {
                "code": p.code,
                "name": p.name,
                "price_vnd": p.price_vnd,
                "description": p.description,
                "feature_count": plan_counts.get(p.id, 0),
                "is_current": p.id == tenant.plan_id,
            }
            for p in plans
        ],
        "features": features,
    }


@router.put("/plan")
def change_plan(
    body: ChangePlanRequest,
    ctx: tuple[User, Tenant] = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    _, tenant = ctx
    plan = db.scalar(select(Plan).where(Plan.code == body.plan_code.strip().lower()))
    if plan is None:
        raise HTTPException(status_code=400, detail="Gói không hợp lệ (free, medium, pro)")
    tenant.plan_id = plan.id
    db.commit()
    return get_marketplace(ctx=ctx, db=db)


@router.post("/features/{feature_code}/purchase")
def purchase_addon(
    feature_code: str,
    ctx: tuple[User, Tenant] = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    _, tenant = ctx
    feature = db.scalar(select(Feature).where(Feature.code == feature_code))
    if feature is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tính năng")

    tf = db.scalar(
        select(TenantFeature).where(
            TenantFeature.tenant_id == tenant.id,
            TenantFeature.feature_id == feature.id,
        )
    )
    if tf is None:
        db.add(
            TenantFeature(
                tenant_id=tenant.id,
                feature_id=feature.id,
                is_addon_purchased=True,
                is_enabled=True,
            )
        )
    else:
        tf.is_addon_purchased = True
        tf.is_enabled = True
    db.commit()
    return next(
        item
        for item in resolve_tenant_features(db, tenant)
        if item["code"] == feature_code
    )


@router.delete("/features/{feature_code}/purchase")
def remove_addon(
    feature_code: str,
    ctx: tuple[User, Tenant] = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    _, tenant = ctx
    feature = db.scalar(select(Feature).where(Feature.code == feature_code))
    if feature is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tính năng")

    tf = db.scalar(
        select(TenantFeature).where(
            TenantFeature.tenant_id == tenant.id,
            TenantFeature.feature_id == feature.id,
        )
    )
    if tf is not None:
        tf.is_addon_purchased = False
        db.commit()
    return next(
        item
        for item in resolve_tenant_features(db, tenant)
        if item["code"] == feature_code
    )


@router.patch("/features/{feature_code}/toggle")
def toggle_feature(
    feature_code: str,
    body: ToggleFeatureRequest,
    ctx: tuple[User, Tenant] = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    _, tenant = ctx
    feature = db.scalar(select(Feature).where(Feature.code == feature_code))
    if feature is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tính năng")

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
    if not (in_plan or (tf and tf.is_addon_purchased)):
        raise HTTPException(
            status_code=403,
            detail="Công ty chưa sở hữu tính năng này. Hãy mua trên Marketplace hoặc nâng gói trước.",
        )

    if tf is None:
        db.add(
            TenantFeature(
                tenant_id=tenant.id,
                feature_id=feature.id,
                is_addon_purchased=False,
                is_enabled=body.is_enabled,
            )
        )
    else:
        tf.is_enabled = body.is_enabled
    db.commit()

    return next(
        item
        for item in resolve_tenant_features(db, tenant)
        if item["code"] == feature_code
    )
