from datetime import datetime, timedelta, timezone
from os import environ
from typing import Callable
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from app.db import get_db, set_tenant_context
from app.entitlements import check_feature_access
from app.models import Tenant, User
from app.security import enforce_tenant_origin

JWT_SECRET = environ.get("JWT_SECRET", "dev-multi-tenant-marketplace-secret-key-32-chars")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 12

password_hasher = PasswordHash.recommended()
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return password_hasher.verify(plain_password, hashed_password)


def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "is_platform_admin": user.is_platform_admin,
        "tenant_id": str(user.tenant_id) if user.tenant_id else None,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=JWT_EXPIRE_HOURS)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
        )
    try:
        payload = jwt.decode(
            credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM]
        )
        user_id = UUID(payload["sub"])
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )
    return user


def require_platform_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform Super-Admin privileges required",
        )
    return user


def get_tenant_context(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> tuple[User, Tenant]:
    """Resolve authenticated tenant, enforce per-tenant Origin binding, and activate PostgreSQL RLS."""
    if user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This endpoint requires a tenant account",
        )
    tenant = db.get(Tenant, user.tenant_id)
    if tenant is None or not tenant.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant account is suspended or not found",
        )
    # Per-tenant Origin check: prevent cross-tenant browser origin spoofing.
    enforce_tenant_origin(request, tenant)
    # Critical Multi-Tenant step: enforce PostgreSQL RLS for this transaction.
    set_tenant_context(db, tenant.id)
    return user, tenant


def require_feature(feature_code: str) -> Callable[..., tuple[User, Tenant]]:
    """FastAPI dependency factory that checks tenant RLS context + feature entitlement."""

    def _dependency(
        ctx: tuple[User, Tenant] = Depends(get_tenant_context),
        db: Session = Depends(get_db),
    ) -> tuple[User, Tenant]:
        user, tenant = ctx
        check_feature_access(db, tenant, feature_code)
        return user, tenant

    return _dependency
