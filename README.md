# Multi-Tenant Feature Marketplace (Demo SaaS)

Dự án mẫu gọn nhẹ minh họa kiến trúc **Multi-Tenant SaaS + Modular Feature Marketplace** bằng **FastAPI + PostgreSQL 18 (Row-Level Security) + Vue 3 + Docker Compose**.

> 📄 **Báo cáo kiến trúc chi tiết:** Xem [docs/multi-tenant-architecture-report.md](docs/multi-tenant-architecture-report.md) (so sánh 3 mô hình Silo / Bridge / Pool + RLS, sơ đồ kiến trúc & luồng request, lược đồ 7 bảng, phân quyền 3 tầng, kết quả kiểm chứng và lộ trình mở rộng Production).

## 1. Kiến trúc cốt lõi

- **Cô lập dữ liệu bằng PostgreSQL RLS (`Pool Model` + `NOBYPASSRLS`):**
  - Ứng dụng kết nối PostgreSQL qua role không phải superuser (`marketplace_app` với `NOBYPASSRLS` trong `backend/docker/init-db.sql`).
  - Bảng dữ liệu nghiệp vụ `workspace_items` bật `ENABLE ROW LEVEL SECURITY` + `FORCE ROW LEVEL SECURITY` theo biến phiên `app.current_tenant_id`.
  - Đầu mỗi request của Tenant, dependency `get_tenant_context` gọi `SELECT set_config('app.current_tenant_id', :tid, true)`. Kể cả khi câu query chạy `SELECT * FROM workspace_items` **không có `WHERE tenant_id`**, PostgreSQL vẫn chỉ trả về dữ liệu của đúng công ty đó (và fail-closed trả 0 dòng nếu chưa set context).
- **3 gói thuê bao + Kho 100 tính năng (Marketplace) + Công tắc Bật/Tắt:**
  - `Free` (10 tính năng), `Medium` (20 tính năng), `Pro` (40 tính năng), tổng cộng **100 tính năng** thuộc 10 danh mục.
  - Công thức tính quyền truy cập trong `backend/app/entitlements.py`:
    ```text
    effective_active = global_enabled AND (in_plan OR is_addon_purchased) AND is_enabled
    ```
  - Bảo vệ ở **cả 2 tầng**: UI tự ẩn/hiện module và Backend cưỡng chế bằng `Depends(require_feature("..."))` trả **`403 Forbidden`** (`FEATURE_NOT_ENTITLED`, `FEATURE_DISABLED`, `FEATURE_GLOBALLY_DISABLED`).
- **2 giao diện tách biệt:**
  - **Platform Super-Admin Dashboard (Control Plane):** Xem tổng quan doanh thu/tenant, tạo/khóa Tenant, đổi gói, quản lý ma trận 100 tính năng cho từng công ty, và **Global Kill-Switch** tắt khẩn cấp 1 tính năng trên toàn hệ thống.
  - **Tenant Portal (Data Plane):** Chọn gói, mua/gỡ tính năng lẻ trên Marketplace, bật/tắt tính năng, dùng 4 module chạy thật (`tasks.core`, `crm.contacts`, `analytics.dashboard`, `reports.export_csv`), kèm nút kiểm chứng trực tiếp **PostgreSQL RLS** và **Backend 403 Gate**.

## 2. Chạy nhanh bằng Docker Compose (1 lệnh)

```sh
docker compose up --build -d --wait
```

Sau khi 3 container (`db`, `api`, `web`) đều `Healthy`:
- **Frontend UI:** <http://localhost:5174>
- **Backend Swagger UI:** <http://localhost:8010/docs>

### Tài khoản mẫu (mật khẩu chung: `demo1234`)

| Tài khoản | Vai trò | Cấu hình mặc định |
| :--- | :--- | :--- |
| `admin@platform.local` | Platform Super-Admin | Quản lý toàn bộ Tenant & 100 tính năng (Global Kill-Switch) |
| `admin@fpt.local` | FPT Corporation | Gói `Pro` (40) + 10 Add-on = **50 tính năng** |
| `admin@vnpt.local` | VNPT Group | Gói `Medium` = **20 tính năng** |
| `admin@viettel.local` | Viettel Telecom | Gói `Free` = **10 tính năng** |
| `admin@mobifone.local` | MobiFone | Gói `Medium` (20) + 5 Add-on = **25 tính năng** |

## 3. Chạy bộ test tự động (chứng minh RLS & Feature Gate)

```sh
docker compose exec -T api python -m unittest discover -s tests -v
```

## 4. Kịch bản demo 2 phút
1. Đăng nhập **FPT** → vào **Workspace** → bấm **Chạy kiểm chứng RLS** (chỉ thấy dữ liệu của FPT) → chuyển nhanh sang **VNPT** ở góc trên phải → bấm lại **Chạy kiểm chứng RLS** (chỉ thấy dữ liệu của VNPT).
2. Ở **VNPT**, bấm **Thử gọi API trực tiếp** trên `reports.export_csv` → nhận **`403 FEATURE_NOT_ENTITLED`**. Sang tab **Chợ 100 tính năng**, bấm **+ Mua lẻ** `reports.export_csv` → quay lại Workspace xuất CSV thành công!
3. Chuyển sang **Platform Super-Admin** → tab **Kho 100 tính năng & Kill-Switch** → gạt tắt `crm.contacts` → chuyển lại sang **FPT** và thấy `crm.contacts` lập tức bị khóa (`403 FEATURE_GLOBALLY_DISABLED`).
