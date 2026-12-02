# Báo cáo Kiến trúc Multi-Tenant & Hệ thống Feature Marketplace

- **Ngày lập báo cáo:** 02/12/2026
- **Dự án tham chiếu (Prototype):** [Minhhai3105/Multi-tenant-marketplace](https://github.com/Minhhai3105/Multi-tenant-marketplace) (`FastAPI` + `PostgreSQL 18 RLS` + `Vue 3` + `Docker Compose`)
- **Mục tiêu:** Tổng hợp lý thuyết kiến trúc **Multi-Tenant SaaS**, phân tích đánh đổi giữa các mô hình cô lập dữ liệu, thiết kế hệ thống **Feature Marketplace (100 tính năng)** và trình bày bằng chứng kiểm chứng thực tế từ mã nguồn prototype.

---

## 1. Tổng quan bài toán Multi-Tenant

**Multi-Tenancy** là kiến trúc phần mềm cho phép **một hệ thống triển khai duy nhất** (ứng dụng, API, hạ tầng) phục vụ đồng thời nhiều tổ chức/khách hàng độc lập gọi là **Tenant** (ví dụ: `FPT`, `VNPT`, `Viettel`, `MobiFone`).

Một hệ thống Multi-Tenant SaaS chuẩn cần giải quyết đồng thời **4 bài toán cốt lõi**:

1. **Cô lập dữ liệu (Data Isolation):** Tuyệt đối không để Tenant A đọc, sửa hoặc chèn nhầm dữ liệu vào không gian của Tenant B — ngay cả khi lập trình viên quên điều kiện lọc `WHERE tenant_id = ...`.
2. **Phân quyền & Tùy biến tính năng theo từng Tenant (Feature Entitlement & Configuration):** Mỗi doanh nghiệp đăng ký gói thuê bao khác nhau (`Free` / `Medium` / `Pro`), có thể mua lẻ tính năng trên Marketplace và tự bật/tắt tính năng riêng mà không ảnh hưởng các doanh nghiệp khác.
3. **Vận hành tập trung (Control Plane):** Đội ngũ vận hành nền tảng (**Platform Super-Admin**) cần nhìn toàn cảnh doanh nghiệp, doanh thu, ma trận tính năng và có công tắc ngắt khẩn cấp toàn hệ thống (**Global Kill-Switch**).
4. **Chi phí hạ tầng & Khả năng mở rộng (Cost & Scalability):** Tối ưu tài nguyên máy chủ, đơn giản hóa triển khai/migration cho hàng trăm đến hàng nghìn Tenant, đồng thời kiểm soát rủi ro **Noisy Neighbor** (một Tenant tải cao làm chậm các Tenant khác).

---

## 2. So sánh 3 mô hình cô lập dữ liệu Multi-Tenant

Khi thiết kế tầng Database cho SaaS, có 3 mô hình kinh điển:

| Tiêu chí | Silo (Database-per-Tenant) | Bridge (Schema-per-Tenant) | Pool (Shared DB + Shared Schema + RLS) |
| --- | --- | --- | --- |
| **Cách tổ chức** | Mỗi Tenant có 1 Database riêng biệt | Chung 1 DB, mỗi Tenant 1 PostgreSQL Schema riêng | Chung 1 DB và chung bộ bảng, phân tách bằng cột `tenant_id` + **PostgreSQL RLS** |
| **Mức độ cô lập dữ liệu** | Cao nhất (cô lập vật lý) | Trung bình–cao (cô lập theo namespace) | Cao về logic, được cưỡng chế cứng ở tầng Database Engine nhờ **RLS** |
| **Chi phí hạ tầng** | Cao nhất (tốn RAM/Connection Pool theo từng DB) | Trung bình | Thấp nhất — tối ưu tài nguyên dùng chung |
| **Schema Migration** | Phức tạp (phải chạy migration qua N database, dễ lệch phiên bản) | Khá phức tạp (chạy qua N schema) | Đơn giản nhất (chạy migration **1 lần duy nhất**) |
| **Backup / Restore theo từng Tenant** | Rất dễ | Khá dễ (dump theo schema) | Cần lọc theo `tenant_id` hoặc PITR |
| **Giới hạn số lượng Tenant** | Hàng chục đến vài trăm | Vài trăm đến ~1.000 schema | Hàng nghìn đến hàng chục nghìn Tenant |
| **Rủi ro Noisy Neighbor** | Thấp | Trung bình | Cao hơn (cần rate limit, timeout, index tốt) |
| **Phù hợp với** | Khách hàng Enterprise yêu cầu tuân thủ nghiêm ngặt (ngân hàng, y tế) | SaaS B2B tầm trung ít thay đổi schema | **SaaS đa doanh nghiệp & Feature Marketplace (lựa chọn của dự án)** |

**Kết luận lựa chọn kiến trúc:** Dự án lựa chọn mô hình **Pool (Shared Database + Shared Schema) kết hợp PostgreSQL Row-Level Security (RLS)** vì tối ưu chi phí vận hành, migration đơn giản 1 lần, dễ quản trị tập trung 100 tính năng trên Marketplace, nhưng vẫn loại bỏ triệt để rủi ro rò rỉ dữ liệu do quên `WHERE tenant_id` ở tầng ứng dụng.

---

## 3. Kiến trúc tổng thể hệ thống

Hệ thống được tách thành **Control Plane** (Platform Super-Admin quản trị nền tảng) và **Application Plane** (Tenant Marketplace & Workspace), kết nối chung qua lớp bảo vệ **JWT + RLS Context + Feature Gate** của FastAPI.

```mermaid
flowchart LR
  subgraph Client["Frontend (Vue 3 + TypeScript)"]
    AdminUI["Platform Admin UI\n(Control Plane)"]
    TenantUI["Tenant Marketplace &\nWorkspace UI"]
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

### Luồng xử lý một Request của Tenant

```mermaid
sequenceDiagram
  autonumber
  participant FE as Vue 3 Frontend
  participant Auth as FastAPI Auth Guard
  participant Ent as Entitlement Engine
  participant PG as PostgreSQL 18 (RLS)

  FE->>Auth: GET /api/workspace/export-csv (Authorization: Bearer JWT)
  Auth->>Auth: Giải mã JWT -> xác định user & tenant_id (không tin input từ client)
  Auth->>PG: SELECT set_config('app.current_tenant_id', :tid, true)
  Auth->>Ent: check_feature_access(db, tenant, "reports.export_csv")

  alt Trượt 1 trong 3 tầng quyền
    Ent-->>FE: 403 Forbidden (GLOBALLY_DISABLED / NOT_ENTITLED / DISABLED)
  else Qua cả 3 tầng quyền
    Ent-->>Auth: Cho phép thực thi
    Auth->>PG: SELECT * FROM workspace_items (không cần WHERE tenant_id)
    PG-->>PG: Áp Policy USING (tenant_id = current_setting(...)::uuid)
    PG-->>FE: 200 OK (chỉ trả đúng dòng của Tenant hiện tại)
  end
```

---

## 4. Cơ chế cô lập dữ liệu cứng bằng PostgreSQL RLS

Trong prototype `Multi-tenant-marketplace`, cơ chế Multi-Tenant hoạt động chặt chẽ qua **5 điểm kỹ thuật nối tiếp nhau**:

### 4.1. Role kết nối không được vượt rào (`NOBYPASSRLS`)
Tập tin `backend/docker/init-db.sql`:

```sql
CREATE ROLE marketplace_app LOGIN PASSWORD :'app_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
```

- **Tại sao bắt buộc?** Tài khoản superuser (`postgres`) mặc định bỏ qua toàn bộ RLS Policy. Việc ép Backend kết nối bằng role thường `marketplace_app` có thuộc tính `NOBYPASSRLS` đảm bảo mọi truy vấn đều đi qua bộ lọc RLS.

### 4.2. Kích hoạt `ENABLE` + `FORCE ROW LEVEL SECURITY` theo nguyên tắc Fail-Closed
Tập tin `backend/app/db.py`:

```sql
ALTER TABLE workspace_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_items FORCE ROW LEVEL SECURITY;

CREATE POLICY workspace_items_tenant_isolation ON workspace_items
USING (
    tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
)
WITH CHECK (
    tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
);
```

- **`FORCE ROW LEVEL SECURITY`:** Nếu chỉ có `ENABLE`, chủ sở hữu bảng (table owner) vẫn bỏ qua RLS. Thêm `FORCE` buộc chính chủ bảng cũng phải tuân thủ Policy.
- **`USING` vs. `WITH CHECK`:** `USING` lọc chiều đọc/sửa/xóa (`SELECT`/`UPDATE`/`DELETE`), còn `WITH CHECK` chặn chiều ghi (`INSERT`/`UPDATE`) mang `tenant_id` của công ty khác.
- **Fail-Closed (`NULLIF(..., '')::uuid`):** Khi một session quên gọi `set_tenant_context`, `current_setting` trả về rỗng → `NULLIF` ra `NULL` → so sánh `tenant_id = NULL` luôn sai → trả **0 dòng** thay vì lộ toàn bộ bảng.

### 4.3. Gắn ngữ cảnh theo phạm vi Transaction (`SET LOCAL`) — An toàn với Connection Pool
Tập tin `backend/app/db.py` và `backend/app/auth.py`:

```python
def set_tenant_context(db: Session, tenant_id: UUID) -> None:
    db.execute(
        text("SELECT set_config('app.current_tenant_id', :tid, true)"),
        {"tid": str(tenant_id)},
    )
```

- Tham số thứ ba `true` trong `set_config(..., true)` tương đương `SET LOCAL`: biến `app.current_tenant_id` **chỉ tồn tại trong đúng 1 transaction của request hiện tại** và tự động xóa khi `COMMIT` hoặc `ROLLBACK`.
- Nhờ đó, khi kết nối DB được trả về **Connection Pool** cho request tiếp theo của Tenant khác (ví dụ từ FPT sang VNPT), hoàn toàn không có rủi ro rò rỉ context giữa các kết nối tái sử dụng.

### 4.4. Nguồn xác định `tenant_id` duy nhất từ JWT đã xác thực
- `tenant_id` không bao giờ lấy từ URL parameter hay request body do trình duyệt gửi lên.
- FastAPI Dependency `get_tenant_context` giải mã JWT đã ký, đối chiếu `user.tenant_id` và trạng thái `tenant.is_active` trong DB rồi mới kích hoạt `set_tenant_context`.

### 4.5. Lớp nghiệp vụ không cần lặp lại `WHERE tenant_id`
- Trong `backend/app/routes/workspace.py`, các API như `/api/workspace/tasks`, `/api/workspace/crm`, `/api/workspace/export-csv` và `/api/workspace/rls-proof` chỉ cần truy vấn bảng `workspace_items` bình thường — PostgreSQL tự động cô lập dữ liệu ở tầng Engine.

---

## 5. Mô hình 7 bảng dữ liệu & Hệ thống Feature Marketplace 3 tầng

### 5.1. Lược đồ 7 bảng PostgreSQL

| Nhóm bảng | Tên bảng | Vai trò chính |
| --- | --- | --- |
| **Platform Catalog** | `plans` | Định nghĩa 3 gói thuê bao (`Free`: 10 tính năng, `Medium`: 20 tính năng, `Pro`: 40 tính năng) |
| **Platform Catalog** | `features` | Danh mục **100 tính năng** thuộc 10 danh mục, giá Add-on và cờ `global_enabled` (Kill-Switch) |
| **Platform Catalog** | `plan_features` | Bảng nối nhiều–nhiều ánh xạ gói thuê bao gồm những tính năng nào |
| **Tenant & Identity** | `tenants` | Danh sách doanh nghiệp (`FPT`, `VNPT`, `Viettel`, `MobiFone`), gói hiện tại và trạng thái `is_active` |
| **Tenant & Identity** | `users` | Tài khoản người dùng (`tenant_id = NULL` cho Platform Super-Admin; gắn `tenant_id` cho tài khoản doanh nghiệp) |
| **Feature Overrides** | `tenant_features` | Lưu quyền mua lẻ (`is_addon_purchased`) và công tắc Bật/Tắt riêng (`is_enabled`) cho từng cặp `(tenant_id, feature_id)` |
| **Tenant Data (RLS)** | `workspace_items` | Dữ liệu nghiệp vụ của từng công ty (Tasks, CRM...), được khóa cứng bằng `FORCE ROW LEVEL SECURITY` |

### 5.2. Cơ chế phân quyền 3 tầng (3-Layer Entitlement Gating)

Mỗi request vào một module có kiểm soát tính năng đi qua hàm `check_feature_access` (`backend/app/entitlements.py`) theo đúng thứ tự ưu tiên:

| Thứ tự | Tầng kiểm tra | Cờ quyết định | Phản hồi khi không đạt | Ý nghĩa nghiệp vụ |
| --- | --- | --- | --- | --- |
| **Tầng 1** | Platform Global Kill-Switch | `features.global_enabled` | `403 FEATURE_GLOBALLY_DISABLED` | Super-Admin khóa khẩn cấp tính năng trên toàn hệ thống (bảo trì / sự cố bảo mật) |
| **Tầng 2** | Quyền sở hữu (Entitlement) | `in_plan OR is_addon_purchased` | `403 FEATURE_NOT_ENTITLED` | Doanh nghiệp chưa có tính năng trong gói và chưa mua lẻ Add-on |
| **Tầng 3** | Công tắc riêng của Tenant | `tenant_features.is_enabled` | `403 FEATURE_DISABLED` | Doanh nghiệp đã sở hữu nhưng tạm tắt trên Workspace (bật lại không mất tiền) |

### 5.3. Cưỡng chế hai lớp (Defense-in-Depth: Frontend + Backend)
- **Frontend (Vue 3):** Đọc danh sách tính năng đã giải quyết (`effective_active`) để ẩn/khóa các module chưa bật, giúp giao diện tinh gọn theo từng doanh nghiệp.
- **Backend (FastAPI):** Mọi endpoint nghiệp vụ đều gắn `Depends(require_feature("<feature_code>"))`. Nếu client cố gọi trực tiếp API bằng `curl`/Postman cho tính năng chưa mua, Backend vẫn chặn cứng với mã lỗi `403 Forbidden`.

---

## 6. Kết quả kiểm chứng trên Prototype

Hệ thống prototype với dữ liệu mẫu **4 doanh nghiệp** (`FPT`: 50 tính năng = Pro 40 + 10 Add-on; `MobiFone`: 25 = Medium 20 + 5 Add-on; `VNPT`: 20 = Medium; `Viettel`: 10 = Free) đã được kiểm chứng qua bộ test tự động trên **Docker PostgreSQL 18** (`backend/tests/test_multitenant.py`) và chạy E2E trên 3 container (`db`, `api`, `web`):

| # | Kịch bản kiểm chứng | Kết quả thực tế |
| --- | --- | --- |
| 1 | `test_seed_has_3_plans_100_features_and_4_demo_tenants` | **PASS** — Xác nhận đủ 3 gói, 100 tính năng và số lượng tính năng sở hữu của 4 Tenant (`50 / 20 / 10 / 25`). |
| 2 | `test_postgresql_rls_isolates_rows_even_without_where_clause` | **PASS** — Thiếu context trả **0 dòng** (fail-closed); FPT/VNPT chạy `SELECT` không `WHERE` chỉ thấy dòng của mình; cố `INSERT` chéo Tenant bị PostgreSQL ném `ProgrammingError` từ `WITH CHECK`. |
| 3 | `test_feature_gate_enforces_plan_and_marketplace_addon` | **PASS** — VNPT gọi `reports.export_csv` bị chặn `403 FEATURE_NOT_ENTITLED`; sau khi mua Add-on được mở ngay (`200 OK`). |
| 4 | `test_tenant_toggle_turns_off_feature_without_losing_entitlement` | **PASS** — FPT tắt `crm.contacts` bị chặn `403 FEATURE_DISABLED` nhưng `is_entitled` vẫn giữ nguyên `True`. |
| 5 | `test_global_kill_switch_blocks_all_tenants_immediately` | **PASS** — Super-Admin tắt `global_enabled` lập tức chặn đồng loạt cả FPT lẫn VNPT với `403 FEATURE_GLOBALLY_DISABLED`. |

Tổng thời gian chạy bộ kiểm thử tự động: **5/5 tests OK (`0.057s`)**, Frontend TypeScript check & production build (`vue-tsc --noEmit && vite build`) **0 lỗi**.

---

## 7. Cân nhắc khi đưa lên Production & Lộ trình mở rộng

Để mở rộng từ bản prototype lên môi trường Production quy mô lớn, cần bổ sung 5 hạng mục sau:

1. **Chiến lược Index tối ưu cho RLS:** Mọi bảng dữ liệu Tenant cần composite index đặt `tenant_id` làm cột dẫn đầu — ví dụ `(tenant_id, module, created_at_utc DESC)` — để PostgreSQL dùng Index Scan thay vì Sequential Scan khi bảng phình to.
2. **Connection Pooling (PgBouncer):** Sử dụng PgBouncer ở chế độ **Transaction Pooling**; kết hợp hoàn hảo với `set_config(..., true)` (`SET LOCAL`) vì mỗi transaction được cô lập và tự reset khi hoàn tất.
3. **Chống Noisy Neighbor:** Áp dụng Rate Limiting theo `tenant_id` ở tầng API Gateway/Redis, giới hạn `statement_timeout` cho truy vấn PostgreSQL và đưa các tác vụ nặng (xuất báo cáo lớn, gửi email hàng loạt) sang hàng đợi bất đồng bộ theo quota từng Tenant.
4. **Hỗ trợ mô hình Hybrid (Pool + Silo cho Enterprise VIP):** Khi có khách hàng lớn yêu cầu lưu trữ riêng do quy định pháp lý/bảo mật, có thể giữ chung tầng ứng dụng và thêm bảng định tuyến kết nối (`tenant_id -> database_dsn`) để tách riêng khách hàng VIP sang Database Silo mà không phải viết lại code nghiệp vụ.
5. **Observability & Audit Log theo Tenant:** Đính `tenant_id` vào mọi structured log, metric và trace; ghi lại lịch sử thao tác quản trị (nâng gói, mua Add-on, bật/tắt Global Kill-Switch) phục vụ đối soát và điều tra sự cố.

---

## 8. Tài liệu tham chiếu trong mã nguồn

- `backend/docker/init-db.sql` — Tạo role `marketplace_app` với `NOBYPASSRLS`.
- `backend/app/db.py` — Khai báo `set_tenant_context`, `clear_tenant_context` và `apply_rls_policies`.
- `backend/app/auth.py` — Xác thực JWT, `get_tenant_context` và dependency `require_feature`.
- `backend/app/entitlements.py` — Logic giải quyết và kiểm tra quyền 3 tầng cho 100 tính năng.
- `backend/app/routes/workspace.py` — 4 module hoạt động thực tế và endpoint kiểm chứng `/api/workspace/rls-proof`.
- `backend/tests/test_multitenant.py` — Bộ 5 test tự động kiểm chứng RLS và Feature Gate trên PostgreSQL 18.
