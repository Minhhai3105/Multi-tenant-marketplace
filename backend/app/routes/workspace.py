import csv
import io

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth import get_tenant_context, require_feature
from app.db import get_db
from app.models import Tenant, User, WorkspaceItem

router = APIRouter(prefix="/api/workspace", tags=["Tenant Workspace (RLS + Feature Gated)"])


class CreateItemRequest(BaseModel):
    title: str
    details: str = ""


def _serialize_item(item: WorkspaceItem) -> dict:
    return {
        "id": str(item.id),
        "tenant_id": str(item.tenant_id),
        "module": item.module,
        "title": item.title,
        "details": item.details,
        "status": item.status,
        "created_at_utc": item.created_at_utc.isoformat(),
    }


@router.get("/tasks")
def list_tasks(
    ctx: tuple[User, Tenant] = Depends(require_feature("tasks.core")),
    db: Session = Depends(get_db),
) -> list[dict]:
    # Notice: NO manual WHERE tenant_id=... filter needed — PostgreSQL RLS enforces isolation!
    rows = db.scalars(
        select(WorkspaceItem)
        .where(WorkspaceItem.module == "tasks")
        .order_by(WorkspaceItem.created_at_utc.desc())
    ).all()
    return [_serialize_item(row) for row in rows]


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
def create_task(
    body: CreateItemRequest,
    ctx: tuple[User, Tenant] = Depends(require_feature("tasks.core")),
    db: Session = Depends(get_db),
) -> dict:
    _, tenant = ctx
    item = WorkspaceItem(
        tenant_id=tenant.id,
        module="tasks",
        title=body.title.strip(),
        details=body.details.strip(),
        status="open",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return _serialize_item(item)


@router.get("/crm")
def list_crm_contacts(
    ctx: tuple[User, Tenant] = Depends(require_feature("crm.contacts")),
    db: Session = Depends(get_db),
) -> list[dict]:
    rows = db.scalars(
        select(WorkspaceItem)
        .where(WorkspaceItem.module == "crm")
        .order_by(WorkspaceItem.created_at_utc.desc())
    ).all()
    return [_serialize_item(row) for row in rows]


@router.post("/crm", status_code=status.HTTP_201_CREATED)
def create_crm_contact(
    body: CreateItemRequest,
    ctx: tuple[User, Tenant] = Depends(require_feature("crm.contacts")),
    db: Session = Depends(get_db),
) -> dict:
    _, tenant = ctx
    item = WorkspaceItem(
        tenant_id=tenant.id,
        module="crm",
        title=body.title.strip(),
        details=body.details.strip(),
        status="active",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return _serialize_item(item)


@router.get("/analytics")
def workspace_analytics(
    ctx: tuple[User, Tenant] = Depends(require_feature("analytics.dashboard")),
    db: Session = Depends(get_db),
) -> dict:
    _, tenant = ctx
    rows = db.scalars(select(WorkspaceItem)).all()
    return {
        "tenant_name": tenant.name,
        "total_items": len(rows),
        "tasks_count": sum(1 for r in rows if r.module == "tasks"),
        "crm_count": sum(1 for r in rows if r.module == "crm"),
    }


@router.get("/export-csv")
def export_workspace_csv(
    ctx: tuple[User, Tenant] = Depends(require_feature("reports.export_csv")),
    db: Session = Depends(get_db),
) -> Response:
    _, tenant = ctx
    rows = db.scalars(
        select(WorkspaceItem).order_by(WorkspaceItem.module, WorkspaceItem.created_at_utc)
    ).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["tenant", "module", "title", "details", "status"])
    for r in rows:
        writer.writerow([tenant.slug, r.module, r.title, r.details, r.status])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{tenant.slug}-workspace.csv"'
        },
    )


@router.get("/rls-proof")
def rls_proof(
    ctx: tuple[User, Tenant] = Depends(get_tenant_context),
    db: Session = Depends(get_db),
) -> dict:
    """Demo endpoint: runs raw SELECT * FROM workspace_items WITHOUT WHERE tenant_id."""
    _, tenant = ctx
    pg_setting = db.execute(
        text("SELECT current_setting('app.current_tenant_id', true)")
    ).scalar_one()
    raw_rows = db.execute(
        text("SELECT id, tenant_id, module, title FROM workspace_items ORDER BY module, title")
    ).mappings().all()
    return {
        "sql_executed": "SELECT id, tenant_id, module, title FROM workspace_items ORDER BY module, title",
        "pg_current_tenant_id": pg_setting,
        "authenticated_tenant": tenant.name,
        "returned_count": len(raw_rows),
        "rows": [
            {
                "id": str(r["id"]),
                "tenant_id": str(r["tenant_id"]),
                "module": r["module"],
                "title": r["title"],
            }
            for r in raw_rows
        ],
    }
