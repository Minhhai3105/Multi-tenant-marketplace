# Multi-Tenant Feature Marketplace (SaaS Demo)

A lightweight reference implementation demonstrating **Multi-Tenant SaaS** architecture with a **Modular Feature Marketplace**, built with **FastAPI**, **PostgreSQL 18 (Row-Level Security)**, **Vue 3**, and **Docker Compose**.

> 📄 **Detailed Architecture Report (Vietnamese):** See [docs/multi-tenant-architecture-report.md](docs/multi-tenant-architecture-report.md) for a comparison of the Silo / Bridge / Pool + RLS isolation models, architecture & request-flow diagrams, 7-table schema, 3-layer entitlement gating, test verification results, and production scaling roadmap.

---

## 1. Core Architecture

```mermaid
flowchart LR
  subgraph Client["Frontend (Vue 3 + TypeScript)"]
    AdminUI["Platform Super-Admin UI\n(Control Plane)"]
    TenantUI["Tenant Portal &\nFeature Marketplace UI"]
  end

  subgraph Backend["Backend (FastAPI)"]
    Guard["Security Guard\n1. Verify JWT\n2. set_tenant_context()\n3. require_feature()"]
    AdminAPI["Admin API\n/api/admin/*"]
    MarketAPI["Marketplace API\n/api/marketplace/*"]
    WorkAPI["Workspace API\n/api/workspace/*"]
  end

  subgraph DB["PostgreSQL 18 (role: marketplace_app · NOBYPASSRLS)"]
    SharedTables["Platform & Config Tables\nplans, features, plan_features,\ntenants, users, tenant_features"]
    RLSTable["Tenant Data Table (FORCE RLS)\nworkspace_items"]
  end

  AdminUI -->|"Bearer JWT"| Guard
  TenantUI -->|"Bearer JWT"| Guard
  Guard -->|"is_platform_admin"| AdminAPI
  Guard -->|"Tenant Admin"| MarketAPI
  Guard -->|"SET LOCAL + 3-Layer Gate"| WorkAPI
  AdminAPI --> SharedTables
  MarketAPI --> SharedTables
  WorkAPI -->|"SQL without WHERE tenant_id"| RLSTable
```

### Hard Tenant Isolation via PostgreSQL RLS (`Pool Model` + `NOBYPASSRLS`)
- The backend connects to PostgreSQL using a non-superuser role (`marketplace_app` with `NOBYPASSRLS`, configured in `backend/docker/init-db.sql`).
- The tenant business table `workspace_items` enforces both `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` scoped to the session variable `app.current_tenant_id`.
- At the start of every authenticated tenant request, the `get_tenant_context` dependency executes `SELECT set_config('app.current_tenant_id', :tid, true)` (`SET LOCAL`, transaction-scoped and connection-pool safe).
- Even when application queries run `SELECT * FROM workspace_items` **without a `WHERE tenant_id` clause**, PostgreSQL returns only rows belonging to the active tenant — and fails closed (0 rows) whenever no tenant context is set.

### 3 Subscription Plans + 100-Feature Marketplace + Per-Tenant Toggles
- **Plans:** `Free` (10 features), `Medium` (20 features), and `Pro` (40 features) drawn from a catalog of **100 features** across 10 categories.
- **3-Layer Entitlement Formula** (`backend/app/entitlements.py`):
  ```text
  effective_active = global_enabled AND (in_plan OR is_addon_purchased) AND is_enabled
  ```
- **Defense-in-Depth Enforcement:** The Vue 3 UI dynamically shows/hides modules based on resolved entitlements, while FastAPI strictly enforces every endpoint with `Depends(require_feature("<feature_code>"))`, returning **`403 Forbidden`** with explicit error codes (`FEATURE_GLOBALLY_DISABLED`, `FEATURE_NOT_ENTITLED`, `FEATURE_DISABLED`).

### Two Separate Interfaces
- **Platform Super-Admin Dashboard (Control Plane):** View platform MRR and tenant summaries, create/suspend tenants, change subscription plans, manage the 100-feature matrix per tenant, and trigger the **Global Kill-Switch** to disable any feature across all tenants immediately.
- **Tenant Portal (Data Plane):** Switch plans, purchase or remove individual Marketplace add-ons, toggle owned features on/off without losing entitlement, use 4 live modules (`tasks.core`, `crm.contacts`, `analytics.dashboard`, `reports.export_csv`), and run built-in **PostgreSQL RLS** and **Backend 403 Gate** verification buttons.

---

## 2. Quick Start with Docker Compose

```sh
docker compose up --build -d --wait
```

Once all three containers (`db`, `api`, `web`) report `Healthy`:
- **Frontend UI:** <http://localhost:5174>
- **Backend Swagger UI:** <http://localhost:8010/docs>

### Demo Accounts (Shared Password: `demo1234`)

| Account | Role / Organization | Default Entitlements |
| :--- | :--- | :--- |
| `admin@platform.local` | Platform Super-Admin | Full platform control & 100-feature Global Kill-Switch |
| `admin@fpt.local` | FPT Corporation | `Pro` plan (40) + 10 Add-ons = **50 features** |
| `admin@vnpt.local` | VNPT Group | `Medium` plan = **20 features** |
| `admin@viettel.local` | Viettel Telecom | `Free` plan = **10 features** |
| `admin@mobifone.local` | MobiFone | `Medium` plan (20) + 5 Add-ons = **25 features** |

---

## 3. Running Automated Tests (RLS & Feature Gate Proof)

Run the PostgreSQL 18 integration test suite inside the running `api` container:

```sh
docker compose exec -T api python -m unittest discover -s tests -v
```

Covered scenarios (`backend/tests/test_multitenant.py`):
1. Seed integrity: 3 plans, 100 features, and 4 demo tenants (`50 / 20 / 10 / 25` entitled features).
2. Fail-closed PostgreSQL RLS isolation without `WHERE tenant_id`, plus cross-tenant `INSERT` rejection via `WITH CHECK`.
3. Plan + Marketplace add-on entitlement gating (`403 FEATURE_NOT_ENTITLED` → `200 OK` after purchase).
4. Per-tenant feature toggle (`403 FEATURE_DISABLED` while preserving `is_entitled = True`).
5. Platform-wide Global Kill-Switch (`403 FEATURE_GLOBALLY_DISABLED` across all tenants immediately).

---

## 4. 2-Minute Demo Walkthrough

1. **Verify PostgreSQL RLS Isolation:** Sign in as **FPT** → open **Workspace** → click **Run RLS Proof** (returns only FPT rows) → switch to **VNPT** from the top-right switcher → click **Run RLS Proof** again (returns only VNPT rows).
2. **Verify Marketplace Add-on & Backend 403 Gate:** As **VNPT**, trigger a direct API call to `reports.export_csv` → receives **`403 FEATURE_NOT_ENTITLED`**. Open the **100-Feature Marketplace** tab, purchase `reports.export_csv` as an add-on → return to Workspace and export CSV successfully (`200 OK`).
3. **Verify Platform Global Kill-Switch:** Switch to **Platform Super-Admin** → open **100-Feature Catalog & Kill-Switch** → disable `crm.contacts` globally → switch back to **FPT** and observe `crm.contacts` immediately blocked with **`403 FEATURE_GLOBALLY_DISABLED`**.

---

## 5. Project Structure

```text
Multi-tenant-marketplace/
├── backend/
│   ├── app/
│   │   ├── main.py                # FastAPI entrypoint, CORS & startup lifespan
│   │   ├── db.py                  # SQLAlchemy engine, SET LOCAL RLS context & policies
│   │   ├── models.py              # 7-table relational schema
│   │   ├── auth.py                # JWT auth, get_tenant_context & require_feature
│   │   ├── entitlements.py        # 3-layer feature entitlement resolver & gate
│   │   ├── seed.py                # Demo seed (3 plans, 100 features, 4 tenants)
│   │   └── routes/                # auth, admin, marketplace, workspace routers
│   ├── docker/init-db.sql         # Creates non-superuser marketplace_app (NOBYPASSRLS)
│   └── tests/test_multitenant.py  # Automated PostgreSQL 18 RLS & Feature Gate tests
├── frontend/                      # Vue 3 + TypeScript + Vite SPA (Nginx runtime)
├── docs/
│   └── multi-tenant-architecture-report.md
└── compose.yaml                   # PostgreSQL 18 + FastAPI + Vue/Nginx stack
```
