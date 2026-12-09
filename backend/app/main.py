from contextlib import asynccontextmanager
from os import environ

from fastapi import FastAPI
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.db import Base, apply_rls_policies, engine
from app.routes.admin import router as admin_router
from app.routes.auth import router as auth_router
from app.routes.marketplace import router as marketplace_router
from app.routes.workspace import router as workspace_router
from app.security import (
    DynamicTenantCORSMiddleware,
    SecurityHeadersMiddleware,
    get_allowed_hosts,
    get_platform_origins,
    invalidate_tenant_origin_cache,
)
from app.seed import seed_database

IS_PRODUCTION = environ.get("ENVIRONMENT", "development").strip().lower() == "production"
ENABLE_DOCS = environ.get("ENABLE_DOCS", "false" if IS_PRODUCTION else "true").strip().lower() == "true"
SEED_DEMO_DATA = environ.get("SEED_DEMO_DATA", "false" if IS_PRODUCTION else "true").strip().lower() == "true"


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Fail fast on invalid platform CORS_ORIGINS (e.g. wildcards '*' or malformed URLs).
    get_platform_origins()
    Base.metadata.create_all(bind=engine)
    apply_rls_policies()
    if SEED_DEMO_DATA:
        with Session(engine) as db:
            seed_database(db)
    invalidate_tenant_origin_cache()
    yield


app = FastAPI(
    title="Multi-Tenant Feature Marketplace API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if ENABLE_DOCS else None,
    redoc_url="/redoc" if ENABLE_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_DOCS else None,
)

# Middleware execution order (outermost -> innermost):
# 1. TrustedHostMiddleware     -> blocks Host header spoofing
# 2. SecurityHeadersMiddleware -> adds nosniff, DENY framing, Referrer-Policy, no-store on /api/*
# 3. DynamicTenantCORSMiddleware -> strict platform + per-tenant origin validation, explicit methods/headers, Vary: Origin
app.add_middleware(DynamicTenantCORSMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=get_allowed_hosts())

app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(marketplace_router)
app.include_router(workspace_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
