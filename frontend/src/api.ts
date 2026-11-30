const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8010'

export interface UserSession {
  access_token: string
  user: {
    id: string
    email: string
    name: string
    role: string
    is_platform_admin: boolean
    tenant: {
      id: string
      slug: string
      name: string
      is_active: boolean
      plan_code: string
      plan_name: string
    } | null
  }
}

export interface PlanInfo {
  code: string
  name: string
  price_vnd: number
  description: string
  feature_count: number
  is_current?: boolean
}

export interface ResolvedFeature {
  id: number
  code: string
  name: string
  category: string
  description: string
  addon_price_vnd: number
  is_live_module: boolean
  global_enabled: boolean
  min_plan: string
  in_plan: boolean
  is_addon_purchased: boolean
  is_entitled: boolean
  is_enabled: boolean
  effective_active: boolean
  inactive_reason: string | null
}

export interface TenantSummary {
  id: string
  slug: string
  name: string
  is_active: boolean
  plan_code: string
  plan_name: string
  entitled_count: number
  active_count: number
  addon_count: number
  monthly_vnd: number
}

export interface AdminOverview {
  stats: {
    total_tenants: number
    active_tenants: number
    total_features: number
    globally_disabled_features: number
    total_mrr_vnd: number
  }
  plans: PlanInfo[]
  tenants: TenantSummary[]
}

export interface GlobalFeatureRow {
  id: number
  code: string
  name: string
  category: string
  description: string
  addon_price_vnd: number
  is_live_module: boolean
  global_enabled: boolean
  entitled_tenants: number
  active_tenants: number
}

export interface WorkspaceItem {
  id: string
  tenant_id: string
  module: string
  title: string
  details: string
  status: string
  created_at_utc: string
}

export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(status: number, detail: unknown) {
    const msg =
      typeof detail === 'string'
        ? detail
        : typeof detail === 'object' && detail !== null && 'message' in detail
          ? String((detail as { message: unknown }).message)
          : `HTTP ${status}`
    super(msg)
    this.status = status
    this.detail = detail
  }
}

async function request<T>(
  path: string,
  options: { method?: string; token?: string; body?: unknown } = {},
): Promise<T> {
  const headers: Record<string, string> = {}
  if (options.token) headers.Authorization = `Bearer ${options.token}`
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'

  const res = await fetch(`${API_BASE}${path}`, {
    method: options.method ?? 'GET',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })
  const contentType = res.headers.get('Content-Type') ?? ''
  const data = contentType.includes('application/json') ? await res.json() : await res.text()
  if (!res.ok) {
    const detail = typeof data === 'object' && data !== null && 'detail' in data ? data.detail : data
    throw new ApiError(res.status, detail)
  }
  return data as T
}

export const api = {
  login: (email: string, password: string) =>
    request<UserSession>('/api/auth/login', { method: 'POST', body: { email, password } }),

  // Platform Admin
  adminOverview: (token: string) => request<AdminOverview>('/api/admin/overview', { token }),
  adminCreateTenant: (token: string, payload: { slug: string; name: string; plan_code: string }) =>
    request<{ id: string; slug: string; name: string; plan_code: string; admin_email: string; default_password: string }>(
      '/api/admin/tenants',
      { method: 'POST', token, body: payload },
    ),
  adminUpdateTenant: (token: string, tenantId: string, payload: { plan_code?: string; is_active?: boolean }) =>
    request('/api/admin/tenants/' + tenantId, { method: 'PATCH', token, body: payload }),
  adminTenantFeatures: (token: string, tenantId: string) =>
    request<{ tenant: TenantSummary; features: ResolvedFeature[] }>(
      `/api/admin/tenants/${tenantId}/features`,
      { token },
    ),
  adminUpdateTenantFeature: (
    token: string,
    tenantId: string,
    featureCode: string,
    payload: { is_addon_purchased?: boolean; is_enabled?: boolean },
  ) =>
    request<ResolvedFeature>(`/api/admin/tenants/${tenantId}/features/${featureCode}`, {
      method: 'PUT',
      token,
      body: payload,
    }),
  adminGlobalFeatures: (token: string) =>
    request<GlobalFeatureRow[]>('/api/admin/features', { token }),
  adminUpdateGlobalFeature: (
    token: string,
    featureCode: string,
    payload: { global_enabled?: boolean; addon_price_vnd?: number },
  ) =>
    request(`/api/admin/features/${featureCode}`, { method: 'PATCH', token, body: payload }),

  // Tenant Marketplace
  getMarketplace: (token: string) =>
    request<{
      tenant: {
        id: string
        slug: string
        name: string
        plan_code: string
        plan_name: string
        entitled_count: number
        active_count: number
        addon_count: number
      }
      plans: PlanInfo[]
      features: ResolvedFeature[]
    }>('/api/marketplace', { token }),
  changePlan: (token: string, plan_code: string) =>
    request('/api/marketplace/plan', { method: 'PUT', token, body: { plan_code } }),
  purchaseAddon: (token: string, featureCode: string) =>
    request<ResolvedFeature>(`/api/marketplace/features/${featureCode}/purchase`, {
      method: 'POST',
      token,
    }),
  removeAddon: (token: string, featureCode: string) =>
    request<ResolvedFeature>(`/api/marketplace/features/${featureCode}/purchase`, {
      method: 'DELETE',
      token,
    }),
  toggleFeature: (token: string, featureCode: string, is_enabled: boolean) =>
    request<ResolvedFeature>(`/api/marketplace/features/${featureCode}/toggle`, {
      method: 'PATCH',
      token,
      body: { is_enabled },
    }),

  // Tenant Workspace (RLS + Feature Gate)
  listTasks: (token: string) => request<WorkspaceItem[]>('/api/workspace/tasks', { token }),
  createTask: (token: string, title: string, details: string) =>
    request<WorkspaceItem>('/api/workspace/tasks', { method: 'POST', token, body: { title, details } }),
  listCrm: (token: string) => request<WorkspaceItem[]>('/api/workspace/crm', { token }),
  createCrm: (token: string, title: string, details: string) =>
    request<WorkspaceItem>('/api/workspace/crm', { method: 'POST', token, body: { title, details } }),
  getAnalytics: (token: string) =>
    request<{ tenant_name: string; total_items: number; tasks_count: number; crm_count: number }>(
      '/api/workspace/analytics',
      { token },
    ),
  exportCsv: (token: string) => request<string>('/api/workspace/export-csv', { token }),
  rlsProof: (token: string) =>
    request<{
      sql_executed: string
      pg_current_tenant_id: string
      authenticated_tenant: string
      returned_count: number
      rows: Array<{ id: string; tenant_id: string; module: string; title: string }>
    }>('/api/workspace/rls-proof', { token }),
}

export function formatVnd(amount: number): string {
  if (amount === 0) return 'Miễn phí'
  return new Intl.NumberFormat('vi-VN').format(amount) + 'đ'
}
