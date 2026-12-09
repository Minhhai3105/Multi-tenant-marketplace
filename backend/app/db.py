from collections.abc import Iterator
from os import environ
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session

DATABASE_URL = environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://marketplace_app:marketplace_dev_pass@localhost:5432/marketplace_db",
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    with Session(engine) as session:
        yield session


def set_tenant_context(db: Session, tenant_id: UUID) -> None:
    """Bind current PostgreSQL transaction to a single tenant for RLS enforcement."""
    db.execute(
        text("SELECT set_config('app.current_tenant_id', :tid, true)"),
        {"tid": str(tenant_id)},
    )


def clear_tenant_context(db: Session) -> None:
    """Clear tenant context inside the current transaction (RLS becomes fail-closed)."""
    db.execute(text("SELECT set_config('app.current_tenant_id', '', true)"))


def apply_rls_policies() -> None:
    """Ensure schema compatibility and enforce fail-closed PostgreSQL RLS on tenant data tables."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "ALTER TABLE tenants ADD COLUMN IF NOT EXISTS allowed_origins TEXT NOT NULL DEFAULT ''"
            )
        )
        conn.execute(text("ALTER TABLE workspace_items ENABLE ROW LEVEL SECURITY"))
        conn.execute(text("ALTER TABLE workspace_items FORCE ROW LEVEL SECURITY"))
        conn.execute(
            text(
                "DROP POLICY IF EXISTS workspace_items_tenant_isolation ON workspace_items"
            )
        )
        conn.execute(
            text(
                """
                CREATE POLICY workspace_items_tenant_isolation ON workspace_items
                USING (
                    tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                )
                WITH CHECK (
                    tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
                )
                """
            )
        )
