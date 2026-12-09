"""Seed 3 plans (Free/Medium/Pro), 100 features, 4 demo tenants (FPT/VNPT/Viettel/Mobifone), and RLS sample data."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.db import set_tenant_context
from app.models import (
    Feature,
    Plan,
    PlanFeature,
    Tenant,
    TenantFeature,
    User,
    WorkspaceItem,
)

# 10 categories x 10 features = 100 features total
FEATURE_CATEGORIES: list[tuple[str, str, list[tuple[str, str, int]]]] = [
    (
        "Tasks",
        "Quản lý công việc",
        [
            ("tasks.core", "Quản lý công việc cơ bản", 150000),
            ("tasks.subtasks", "Công việc con (Subtasks)", 150000),
            ("tasks.kanban", "Bảng kéo thả Kanban", 200000),
            ("tasks.gantt", "Biểu đồ tiến độ Gantt", 300000),
            ("tasks.recurring", "Lặp lại công việc định kỳ", 200000),
            ("tasks.templates", "Mẫu dự án dựng sẵn", 200000),
            ("tasks.time_tracking", "Chấm giờ thực hiện", 250000),
            ("tasks.dependencies", "Ràng buộc phụ thuộc task", 250000),
            ("tasks.milestones", "Quản lý cột mốc (Milestone)", 200000),
            ("tasks.sla", "Cảnh báo quá hạn SLA", 350000),
        ],
    ),
    (
        "CRM",
        "Quản lý khách hàng",
        [
            ("crm.contacts", "Danh bạ khách hàng CRM", 250000),
            ("crm.deals", "Quản lý cơ hội bán hàng", 300000),
            ("crm.pipeline", "Phễu bán hàng đa bước", 300000),
            ("crm.companies", "Hồ sơ khách hàng doanh nghiệp", 250000),
            ("crm.quotes", "Tạo báo giá nhanh", 300000),
            ("crm.contracts", "Lưu trữ hợp đồng", 350000),
            ("crm.lead_scoring", "Chấm điểm khách hàng tiềm năng", 400000),
            ("crm.call_log", "Lịch sử cuộc gọi chăm sóc", 250000),
            ("crm.tickets", "Phiếu hỗ trợ khách hàng", 300000),
            ("crm.portal", "Cổng tự phục vụ cho khách hàng", 450000),
        ],
    ),
    (
        "Analytics",
        "Phân tích & Báo cáo",
        [
            ("analytics.dashboard", "Dashboard thống kê tổng quan", 300000),
            ("analytics.kpi", "Theo dõi KPI phòng ban", 350000),
            ("analytics.funnel", "Phân tích tỷ lệ chuyển đổi", 350000),
            ("analytics.cohort", "Phân tích giữ chân khách hàng", 400000),
            ("analytics.forecast", "Dự báo doanh thu theo quý", 450000),
            ("analytics.custom_charts", "Tự vẽ biểu đồ tùy chỉnh", 400000),
            ("analytics.realtime", "Bảng điều khiển thời gian thực", 500000),
            ("analytics.team_velocity", "Đo lường hiệu suất đội nhóm", 300000),
            ("analytics.heatmaps", "Bản đồ nhiệt tương tác", 350000),
            ("analytics.exec_digest", "Bản tin tổng hợp cho lãnh đạo", 300000),
        ],
    ),
    (
        "Reports",
        "Xuất dữ liệu & Tài liệu",
        [
            ("reports.export_csv", "Xuất dữ liệu ra file CSV", 250000),
            ("reports.export_pdf", "Xuất báo cáo PDF có logo riêng", 300000),
            ("reports.export_excel", "Xuất bảng tính Excel nhiều sheet", 300000),
            ("reports.scheduled_email", "Gửi báo cáo định kỳ qua Email", 350000),
            ("reports.custom_sql", "Trình tạo báo cáo nâng cao", 500000),
            ("reports.doc_builder", "Trình soạn tài liệu nội bộ", 250000),
            ("reports.e_sign", "Ký số tài liệu điện tử", 450000),
            ("reports.watermark", "Đóng dấu bản quyền tài liệu", 250000),
            ("reports.archive", "Lưu trữ báo cáo dài hạn", 300000),
            ("reports.share_links", "Chia sẻ báo cáo qua link có mật khẩu", 250000),
        ],
    ),
    (
        "Automation",
        "Tự động hóa quy trình",
        [
            ("automation.rules", "Tự động hóa If-This-Then-That", 350000),
            ("automation.webhooks", "Outbound Webhooks thời gian thực", 350000),
            ("automation.approvals", "Luồng duyệt nhiều cấp", 400000),
            ("automation.email_triggers", "Gửi email tự động theo sự kiện", 300000),
            ("automation.slack_sync", "Đồng bộ thông báo Slack/Teams", 300000),
            ("automation.api_keys", "Quản lý REST API Keys riêng", 400000),
            ("automation.scheduler", "Bộ lập lịch tác vụ tự động", 300000),
            ("automation.bulk_actions", "Cập nhật dữ liệu hàng loạt", 250000),
            ("automation.form_intake", "Biểu mẫu tiếp nhận yêu cầu tự động", 250000),
            ("automation.workflow_builder", "Trình kéo thả quy trình doanh nghiệp", 500000),
        ],
    ),
    (
        "Security",
        "Bảo mật & Quản trị",
        [
            ("security.audit_log", "Nhật ký thao tác Audit Log", 350000),
            ("security.sso_saml", "Đăng nhập một lần SSO / SAML", 600000),
            ("security.mfa", "Xác thực 2 lớp bắt buộc (MFA)", 300000),
            ("security.ip_whitelist", "Giới hạn dải IP truy cập", 400000),
            ("security.custom_roles", "Tùy biến vai trò RBAC chi tiết", 450000),
            ("security.session_control", "Quản lý & thu hồi thiết bị đăng nhập", 300000),
            ("security.data_retention", "Chính sách tự động xóa dữ liệu cũ", 400000),
            ("security.dlp", "Cảnh báo chống thất thoát dữ liệu", 550000),
            ("security.encryption_byok", "Mã hóa bằng khóa riêng (BYOK)", 700000),
            ("security.compliance_pack", "Bộ báo cáo tuân thủ ISO/SOC2", 600000),
        ],
    ),
    (
        "HR",
        "Nhân sự & Tổ chức",
        [
            ("hr.directory", "Danh bạ nhân sự công ty", 200000),
            ("hr.org_chart", "Sơ đồ cơ cấu tổ chức", 250000),
            ("hr.leave", "Quản lý nghỉ phép & duyệt đơn", 300000),
            ("hr.attendance", "Chấm công trực tuyến", 300000),
            ("hr.onboarding", "Checklist hội nhập nhân viên mới", 250000),
            ("hr.reviews", "Đánh giá năng lực định kỳ", 350000),
            ("hr.recruitment", "Theo dõi ứng viên tuyển dụng", 400000),
            ("hr.training", "Quản lý đào tạo nội bộ", 300000),
            ("hr.assets", "Cấp phát & quản lý tài sản IT", 300000),
            ("hr.shift_planning", "Xếp ca làm việc linh hoạt", 300000),
        ],
    ),
    (
        "Finance",
        "Tài chính & Chi phí",
        [
            ("finance.invoices", "Quản lý hóa đơn bán hàng", 300000),
            ("finance.expenses", "Đề nghị thanh toán & hoàn ứng", 300000),
            ("finance.budgets", "Theo dõi ngân sách phòng ban", 350000),
            ("finance.purchase_orders", "Đơn đặt hàng nhà cung cấp (PO)", 350000),
            ("finance.multi_currency", "Hỗ trợ đa tiền tệ (VND/USD/JPY)", 400000),
            ("finance.tax_rules", "Cấu hình thuế VAT tự động", 300000),
            ("finance.reconciliation", "Đối soát sao kê ngân hàng", 450000),
            ("finance.recurring_billing", "Thu phí định kỳ tự động", 400000),
            ("finance.cost_centers", "Hạch toán theo trung tâm chi phí", 400000),
            ("finance.erp_connector", "Kết nối phần mềm kế toán ERP", 550000),
        ],
    ),
    (
        "Comms",
        "Giao tiếp & Cộng tác",
        [
            ("comms.announcements", "Bảng tin thông báo nội bộ", 150000),
            ("comms.comments", "Bình luận & gắn thẻ @mention", 150000),
            ("comms.channels", "Kênh thảo luận theo phòng ban", 250000),
            ("comms.notifications", "Trung tâm thông báo đa kênh", 200000),
            ("comms.email_templates", "Tùy biến mẫu email thương hiệu", 250000),
            ("comms.calendar_sync", "Đồng bộ Google/Outlook Calendar", 300000),
            ("comms.meeting_notes", "Biên bản họp & phân công việc", 250000),
            ("comms.polls", "Khảo sát & bình chọn nhanh", 200000),
            ("comms.knowledge_base", "Wiki tri thức nội bộ", 300000),
            ("comms.custom_domain", "Gắn tên miền riêng (White-label)", 500000),
        ],
    ),
    (
        "AI",
        "Trợ lý AI thông minh",
        [
            ("ai.assistant", "Trợ lý hỏi đáp dữ liệu nội bộ", 500000),
            ("ai.summarize", "Tóm tắt cuộc họp & tài liệu dài", 400000),
            ("ai.task_generator", "Tự động tách task từ yêu cầu", 400000),
            ("ai.email_draft", "Soạn thảo email chăm sóc khách hàng", 350000),
            ("ai.anomaly_detect", "Cảnh báo bất thường dữ liệu", 500000),
            ("ai.smart_search", "Tìm kiếm ngữ nghĩa Semantic Search", 450000),
            ("ai.translation", "Dịch đa ngôn ngữ tự động", 350000),
            ("ai.sentiment", "Phân tích cảm xúc phản hồi khách", 450000),
            ("ai.ocr_invoice", "Trích xuất hóa đơn bằng OCR AI", 500000),
            ("ai.copilot_analytics", "Hỏi đáp số liệu bằng ngôn ngữ tự nhiên", 600000),
        ],
    ),
]

LIVE_MODULE_CODES = {
    "tasks.core",
    "crm.contacts",
    "analytics.dashboard",
    "reports.export_csv",
}


DEMO_TENANT_ORIGINS = {
    "fpt": "https://fpt.marketplace.local",
    "vnpt": "https://vnpt.marketplace.local",
    "viettel": "https://viettel.marketplace.local",
    "mobifone": "https://mobifone.marketplace.local",
}


def seed_database(db: Session) -> None:
    """Populate initial demo plans, 100 features, 4 tenants, demo users, and RLS workspace items."""
    if db.scalar(select(Plan.id).limit(1)) is not None:
        # Backfill demo per-tenant origins on already-seeded dev volumes.
        updated = False
        for slug, default_origin in DEMO_TENANT_ORIGINS.items():
            tenant = db.scalar(select(Tenant).where(Tenant.slug == slug))
            if tenant is not None and not tenant.allowed_origins.strip():
                tenant.allowed_origins = default_origin
                updated = True
        if updated:
            db.commit()
        return

    # 1) Create 3 plans: Free, Medium, Pro
    plan_free = Plan(
        code="free",
        name="Free",
        price_vnd=0,
        description="Gói cơ bản gồm 10 tính năng thiết yếu để bắt đầu.",
    )
    plan_medium = Plan(
        code="medium",
        name="Medium",
        price_vnd=2900000,
        description="Gói doanh nghiệp vừa gồm 20 tính năng (Tasks, CRM, Analytics...).",
    )
    plan_pro = Plan(
        code="pro",
        name="Pro",
        price_vnd=7900000,
        description="Gói chuyên nghiệp gồm 40 tính năng (đủ 4 module trực tiếp + Automation & Security).",
    )
    db.add_all([plan_free, plan_medium, plan_pro])
    db.flush()

    # 2) Create 100 features across 10 categories
    all_features: list[Feature] = []
    by_code: dict[str, Feature] = {}
    for category, cat_desc, items in FEATURE_CATEGORIES:
        for code, name, addon_price in items:
            feat = Feature(
                code=code,
                name=name,
                category=category,
                description=f"{name} — thuộc nhóm {cat_desc}.",
                addon_price_vnd=addon_price,
                is_live_module=code in LIVE_MODULE_CODES,
                global_enabled=True,
            )
            db.add(feat)
            all_features.append(feat)
            by_code[code] = feat
    db.flush()

    # 3) Map features to plans:
    #    - Free   = 10 features (includes tasks.core)
    #    - Medium = 20 features (Free 10 + 10 more, includes crm.contacts & analytics.dashboard)
    #    - Pro    = 40 features (Medium 20 + 20 more, includes reports.export_csv)
    free_codes = [
        "tasks.core",
        "tasks.subtasks",
        "tasks.kanban",
        "tasks.recurring",
        "tasks.templates",
        "hr.directory",
        "comms.announcements",
        "comms.comments",
        "comms.notifications",
        "comms.polls",
    ]
    medium_extra_codes = [
        "crm.contacts",
        "crm.companies",
        "crm.deals",
        "analytics.dashboard",
        "analytics.kpi",
        "tasks.gantt",
        "tasks.time_tracking",
        "hr.leave",
        "comms.channels",
        "comms.knowledge_base",
    ]
    pro_extra_codes = [
        "reports.export_csv",
        "reports.export_pdf",
        "reports.export_excel",
        "reports.scheduled_email",
        "crm.pipeline",
        "crm.quotes",
        "crm.contracts",
        "crm.tickets",
        "analytics.funnel",
        "analytics.forecast",
        "analytics.custom_charts",
        "automation.rules",
        "automation.webhooks",
        "automation.approvals",
        "automation.email_triggers",
        "security.audit_log",
        "security.mfa",
        "security.custom_roles",
        "finance.invoices",
        "finance.expenses",
    ]

    free_set = set(free_codes)
    medium_set = free_set | set(medium_extra_codes)
    pro_set = medium_set | set(pro_extra_codes)

    for code in free_set:
        db.add(PlanFeature(plan_id=plan_free.id, feature_id=by_code[code].id))
    for code in medium_set:
        db.add(PlanFeature(plan_id=plan_medium.id, feature_id=by_code[code].id))
    for code in pro_set:
        db.add(PlanFeature(plan_id=plan_pro.id, feature_id=by_code[code].id))
    db.flush()

    # 4) Create 4 demo tenants matching mentor's example:
    #    - FPT      : Pro (40) + 10 add-ons = 50 features!
    #    - VNPT     : Medium (20)           = 20 features!
    #    - Viettel  : Free (10)             = 10 features!
    #    - Mobifone : Medium (20) + 5 add-ons (including reports.export_csv) = 25 features!
    fpt = Tenant(
        slug="fpt",
        name="FPT Corporation",
        plan_id=plan_pro.id,
        allowed_origins="https://fpt.marketplace.local",
    )
    vnpt = Tenant(
        slug="vnpt",
        name="VNPT Group",
        plan_id=plan_medium.id,
        allowed_origins="https://vnpt.marketplace.local",
    )
    viettel = Tenant(
        slug="viettel",
        name="Viettel Telecom",
        plan_id=plan_free.id,
        allowed_origins="https://viettel.marketplace.local",
    )
    mobifone = Tenant(
        slug="mobifone",
        name="MobiFone",
        plan_id=plan_medium.id,
        allowed_origins="https://mobifone.marketplace.local",
    )
    db.add_all([fpt, vnpt, viettel, mobifone])
    db.flush()

    fpt_addons = [
        "ai.assistant",
        "ai.summarize",
        "ai.task_generator",
        "ai.email_draft",
        "ai.smart_search",
        "security.sso_saml",
        "security.ip_whitelist",
        "finance.budgets",
        "finance.erp_connector",
        "comms.custom_domain",
    ]
    for code in fpt_addons:
        db.add(
            TenantFeature(
                tenant_id=fpt.id,
                feature_id=by_code[code].id,
                is_addon_purchased=True,
                is_enabled=True,
            )
        )

    mobifone_addons = [
        "reports.export_csv",
        "reports.export_pdf",
        "automation.webhooks",
        "security.audit_log",
        "ai.assistant",
    ]
    for code in mobifone_addons:
        db.add(
            TenantFeature(
                tenant_id=mobifone.id,
                feature_id=by_code[code].id,
                is_addon_purchased=True,
                is_enabled=True,
            )
        )

    # 5) Create 5 demo users (password: demo1234)
    demo_pw = hash_password("demo1234")
    db.add_all(
        [
            User(
                email="admin@platform.local",
                name="Platform Super Admin",
                password_hash=demo_pw,
                is_platform_admin=True,
                tenant_id=None,
                role="super_admin",
            ),
            User(
                email="admin@fpt.local",
                name="Admin FPT",
                password_hash=demo_pw,
                is_platform_admin=False,
                tenant_id=fpt.id,
                role="tenant_admin",
            ),
            User(
                email="admin@vnpt.local",
                name="Admin VNPT",
                password_hash=demo_pw,
                is_platform_admin=False,
                tenant_id=vnpt.id,
                role="tenant_admin",
            ),
            User(
                email="admin@viettel.local",
                name="Admin Viettel",
                password_hash=demo_pw,
                is_platform_admin=False,
                tenant_id=viettel.id,
                role="tenant_admin",
            ),
            User(
                email="admin@mobifone.local",
                name="Admin MobiFone",
                password_hash=demo_pw,
                is_platform_admin=False,
                tenant_id=mobifone.id,
                role="tenant_admin",
            ),
        ]
    )
    db.flush()

    # 6) Seed isolated RLS workspace data per tenant (setting tenant context before each insert!)
    seed_items: list[tuple[Tenant, list[tuple[str, str, str, str]]]] = [
        (
            fpt,
            [
                ("tasks", "[FPT] Triển khai cổng AI cho khách hàng Nhật", "Ưu tiên Q4 - Team FPT Software", "in_progress"),
                ("tasks", "[FPT] Kiểm thử tải hạ tầng Cloud", "Đạt 10k concurrent users", "open"),
                ("crm", "[FPT] Khách hàng: Tập đoàn Toyota", "Hợp đồng Enterprise 2026 - Gói Pro", "active"),
                ("crm", "[FPT] Khách hàng: Ngân hàng TPBank", "Đang gia hạn gói hỗ trợ 24/7", "active"),
            ],
        ),
        (
            vnpt,
            [
                ("tasks", "[VNPT] Nâng cấp hệ thống cáp quang miền Bắc", "Hoàn tất trước cuối tháng", "in_progress"),
                ("crm", "[VNPT] Khách hàng: Bộ Thông tin & Truyền thông", "Dự án chuyển đổi số công", "active"),
            ],
        ),
        (
            viettel,
            [
                ("tasks", "[Viettel] Mở rộng trạm phát sóng 5G nội đô", "Khu vực Hà Nội & TP.HCM", "open"),
                ("crm", "[Viettel] Khách hàng: Cảng Sài Gòn", "Đề xuất gói mạng riêng 5G Private", "active"),
            ],
        ),
        (
            mobifone,
            [
                ("tasks", "[MobiFone] Ra mắt gói cước doanh nghiệp mới", "Phối hợp marketing & kỹ thuật", "open"),
                ("crm", "[MobiFone] Khách hàng: Chuỗi bán lẻ WinMart", "Triển khai tổng đài chăm sóc", "active"),
            ],
        ),
    ]
    for tenant, rows in seed_items:
        set_tenant_context(db, tenant.id)
        for module, title, details, item_status in rows:
            db.add(
                WorkspaceItem(
                    tenant_id=tenant.id,
                    module=module,
                    title=title,
                    details=details,
                    status=item_status,
                )
            )
        db.flush()

    db.commit()
