from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_current_user, verify_password
from app.db import get_db
from app.models import Plan, Tenant, User

router = APIRouter(prefix="/api/auth", tags=["Auth"])


class LoginRequest(BaseModel):
    email: str
    password: str


def _serialize_user(db: Session, user: User) -> dict:
    tenant_info = None
    if user.tenant_id is not None:
        tenant = db.get(Tenant, user.tenant_id)
        if tenant is not None:
            plan = db.get(Plan, tenant.plan_id)
            tenant_info = {
                "id": str(tenant.id),
                "slug": tenant.slug,
                "name": tenant.name,
                "is_active": tenant.is_active,
                "plan_code": plan.code if plan else None,
                "plan_name": plan.name if plan else None,
            }
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "is_platform_admin": user.is_platform_admin,
        "tenant": tenant_info,
    }


@router.post("/login")
def login(body: LoginRequest, db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email hoặc mật khẩu không đúng",
        )
    if user.tenant_id is not None:
        tenant = db.get(Tenant, user.tenant_id)
        if tenant is None or not tenant.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tài khoản doanh nghiệp đang bị tạm khóa",
            )
    return {
        "access_token": create_access_token(user),
        "user": _serialize_user(db, user),
    }


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return _serialize_user(db, user)
