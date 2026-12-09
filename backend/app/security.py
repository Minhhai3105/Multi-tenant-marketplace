"""Security helpers and middlewares for Multi-Tenant CORS, Origin Binding, and HTTP headers."""

from collections.abc import Iterable
from os import environ
import time
from urllib.parse import urlparse

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.db import engine
from app.models import Tenant

ALLOWED_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
ALLOWED_HEADERS = ("Authorization", "Content-Type")
ALLOWED_METHODS_HEADER = ", ".join(ALLOWED_METHODS)
ALLOWED_HEADERS_HEADER = ", ".join(ALLOWED_HEADERS)
ORIGIN_CACHE_TTL_SECONDS = 30.0

_tenant_origins_cache: set[str] = set()
_tenant_origins_expires_at: float = 0.0


def normalize_origin(raw: str) -> str:
    """Validate and normalize a single browser origin (scheme://host[:port])."""
    origin = raw.strip().rstrip("/")
    if not origin:
        raise ValueError("Origin must not be empty")
    if "*" in origin:
        raise ValueError("Wildcard origins ('*') are forbidden for security")
    parsed = urlparse(origin)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported origin scheme in '{origin}' (only http/https allowed)")
    if not parsed.hostname:
        raise ValueError(f"Origin '{origin}' must include a hostname")
    if parsed.path not in ("", "/") or parsed.params or parsed.query or parsed.fragment:
        raise ValueError(f"Origin '{origin}' must not include path, query, or fragment")
    if parsed.username or parsed.password:
        raise ValueError(f"Origin '{origin}' must not include embedded credentials")
    port_part = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme.lower()}://{parsed.hostname.lower()}{port_part}"


def parse_origins(values: str | Iterable[str] | None) -> list[str]:
    """Parse and strictly validate a comma-separated string or iterable of origins."""
    if values is None:
        return []
    raw_items = values.split(",") if isinstance(values, str) else list(values)
    result: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        trimmed = item.strip()
        if not trimmed:
            continue
        normalized = normalize_origin(trimmed)
        if normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result


def get_platform_origins() -> list[str]:
    raw = environ.get("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    return parse_origins(raw)


def get_allowed_hosts() -> list[str]:
    raw = environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1,api,testserver")
    hosts = [h.strip() for h in raw.split(",") if h.strip()]
    return hosts or ["localhost", "127.0.0.1"]


def invalidate_tenant_origin_cache() -> None:
    global _tenant_origins_expires_at
    _tenant_origins_expires_at = 0.0


def _load_active_tenant_origins() -> set[str]:
    global _tenant_origins_cache, _tenant_origins_expires_at
    now = time.monotonic()
    if now < _tenant_origins_expires_at:
        return _tenant_origins_cache

    origins: set[str] = set()
    try:
        with Session(engine) as db:
            rows = db.scalars(
                select(Tenant.allowed_origins).where(Tenant.is_active.is_(True))
            ).all()
        for raw in rows:
            for item in parse_origins(raw):
                origins.add(item)
    except Exception:
        # Fail closed: if DB is unavailable, allow only platform origins.
        return set()

    _tenant_origins_cache = origins
    _tenant_origins_expires_at = now + ORIGIN_CACHE_TTL_SECONDS
    return origins


def is_origin_allowed_globally(origin: str) -> bool:
    try:
        normalized = normalize_origin(origin)
    except ValueError:
        return False
    if normalized in get_platform_origins():
        return True
    return normalized in _load_active_tenant_origins()


def enforce_tenant_origin(request: Request, tenant: Tenant) -> None:
    """
    Verify that a browser Origin header on a tenant-scoped request is authorized
    either as a shared Platform Portal origin OR as one of THIS tenant's allowed_origins.
    Prevents another tenant's domain from calling APIs with this tenant's token.
    """
    raw_origin = request.headers.get("origin")
    if not raw_origin:
        return
    try:
        normalized = normalize_origin(raw_origin)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "TENANT_ORIGIN_FORBIDDEN",
                "message": "Invalid Origin header format",
            },
        ) from exc

    allowed_for_tenant = set(get_platform_origins()) | set(parse_origins(tenant.allowed_origins))
    if normalized not in allowed_for_tenant:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "TENANT_ORIGIN_FORBIDDEN",
                "message": f"Origin '{normalized}' is not authorized for tenant '{tenant.slug}'",
                "tenant_slug": tenant.slug,
                "origin": normalized,
            },
        )


def _append_vary_origin(response: Response) -> None:
    existing = response.headers.get("Vary", "")
    parts = [p.strip() for p in existing.split(",") if p.strip()]
    if not any(p.lower() == "origin" for p in parts):
        parts.append("Origin")
        response.headers["Vary"] = ", ".join(parts)


class DynamicTenantCORSMiddleware(BaseHTTPMiddleware):
    """
    Strict Multi-Tenant CORS middleware:
    - Validates Origin against platform origins + active per-tenant allowed_origins in PostgreSQL.
    - Explicit method & header allowlists (no wildcard '*').
    - Always adds 'Vary: Origin' to prevent proxy/CDN cache poisoning.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        origin = request.headers.get("origin")
        is_preflight = (
            request.method == "OPTIONS"
            and origin is not None
            and "access-control-request-method" in request.headers
        )

        if is_preflight:
            if not origin or not is_origin_allowed_globally(origin):
                resp = Response(status_code=status.HTTP_403_FORBIDDEN)
                _append_vary_origin(resp)
                return resp

            req_method = request.headers.get("access-control-request-method", "").upper()
            if req_method not in ALLOWED_METHODS:
                resp = Response(status_code=status.HTTP_403_FORBIDDEN)
                _append_vary_origin(resp)
                return resp

            req_headers_raw = request.headers.get("access-control-request-headers", "")
            allowed_lower = {h.lower() for h in ALLOWED_HEADERS}
            if req_headers_raw:
                requested = [h.strip().lower() for h in req_headers_raw.split(",") if h.strip()]
                if any(h not in allowed_lower for h in requested):
                    resp = Response(status_code=status.HTTP_403_FORBIDDEN)
                    _append_vary_origin(resp)
                    return resp

            normalized = normalize_origin(origin)
            resp = Response(status_code=status.HTTP_204_NO_CONTENT)
            resp.headers["Access-Control-Allow-Origin"] = normalized
            resp.headers["Access-Control-Allow-Methods"] = ALLOWED_METHODS_HEADER
            resp.headers["Access-Control-Allow-Headers"] = ALLOWED_HEADERS_HEADER
            resp.headers["Access-Control-Max-Age"] = "600"
            _append_vary_origin(resp)
            return resp

        response = await call_next(request)
        if origin and is_origin_allowed_globally(origin):
            response.headers["Access-Control-Allow-Origin"] = normalize_origin(origin)
            response.headers["Access-Control-Expose-Headers"] = "Content-Disposition"
            _append_vary_origin(response)
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline defensive HTTP security headers on every response."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
