<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  api,
  ApiError,
  formatVnd,
  type AdminOverview,
  type GlobalFeatureRow,
  type ResolvedFeature,
  type TenantSummary,
} from '../api'

const props = defineProps<{ token: string }>()

const overview = ref<AdminOverview | null>(null)
const globalFeatures = ref<GlobalFeatureRow[]>([])
const selectedTenant = ref<TenantSummary | null>(null)
const tenantFeatures = ref<ResolvedFeature[]>([])

const activeTab = ref<'tenants' | 'killswitch'>('tenants')
const search = ref('')
const categoryFilter = ref('ALL')
const message = ref('')
const errorMsg = ref('')

const newSlug = ref('')
const newName = ref('')
const newPlan = ref('free')
const creating = ref(false)

async function loadOverview() {
  errorMsg.value = ''
  try {
    const [ov, gf] = await Promise.all([
      api.adminOverview(props.token),
      api.adminGlobalFeatures(props.token),
    ])
    overview.value = ov
    globalFeatures.value = gf
    if (selectedTenant.value) {
      const updated = ov.tenants.find((t) => t.id === selectedTenant.value?.id)
      if (updated) {
        selectedTenant.value = updated
        await openTenantMatrix(updated, false)
      }
    }
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : 'Lỗi tải dữ liệu Platform Admin'
  }
}

async function openTenantMatrix(tenant: TenantSummary, resetSearch = true) {
  selectedTenant.value = tenant
  if (resetSearch) {
    search.value = ''
    categoryFilter.value = 'ALL'
  }
  const res = await api.adminTenantFeatures(props.token, tenant.id)
  tenantFeatures.value = res.features
}

async function createTenant() {
  creating.value = true
  errorMsg.value = ''
  message.value = ''
  try {
    const res = await api.adminCreateTenant(props.token, {
      slug: newSlug.value,
      name: newName.value,
      plan_code: newPlan.value,
    })
    message.value = `Đã tạo Tenant "${res.name}" — tài khoản đăng nhập: ${res.admin_email} / ${res.default_password}`
    newSlug.value = ''
    newName.value = ''
    newPlan.value = 'free'
    await loadOverview()
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : 'Không tạo được Tenant'
  } finally {
    creating.value = false
  }
}

async function changeTenantPlan(tenant: TenantSummary, planCode: string) {
  await api.adminUpdateTenant(props.token, tenant.id, { plan_code: planCode })
  message.value = `Đã đổi gói của ${tenant.name} sang ${planCode.toUpperCase()}`
  await loadOverview()
}

async function toggleTenantActive(tenant: TenantSummary) {
  await api.adminUpdateTenant(props.token, tenant.id, { is_active: !tenant.is_active })
  message.value = tenant.is_active ? `Đã tạm khóa ${tenant.name}` : `Đã mở khóa ${tenant.name}`
  await loadOverview()
}

async function updateTenantFeature(
  feat: ResolvedFeature,
  payload: { is_addon_purchased?: boolean; is_enabled?: boolean },
) {
  if (!selectedTenant.value) return
  await api.adminUpdateTenantFeature(props.token, selectedTenant.value.id, feat.code, payload)
  await loadOverview()
}

async function toggleGlobalKillSwitch(feat: GlobalFeatureRow) {
  const nextState = !feat.global_enabled
  await api.adminUpdateGlobalFeature(props.token, feat.code, { global_enabled: nextState })
  message.value = nextState
    ? `Đã bật lại toàn hệ thống: ${feat.name}`
    : `GLOBAL KILL-SWITCH: Đã tắt khẩn cấp "${feat.name}" trên tất cả Tenant!`
  await loadOverview()
}

const categories = computed(() => {
  const set = new Set(globalFeatures.value.map((f) => f.category))
  return ['ALL', ...Array.from(set)]
})

const filteredTenantFeatures = computed(() =>
  tenantFeatures.value.filter((f) => {
    if (categoryFilter.value !== 'ALL' && f.category !== categoryFilter.value) return false
    const q = search.value.trim().toLowerCase()
    return !q || f.name.toLowerCase().includes(q) || f.code.toLowerCase().includes(q)
  }),
)

const filteredGlobalFeatures = computed(() =>
  globalFeatures.value.filter((f) => {
    if (categoryFilter.value !== 'ALL' && f.category !== categoryFilter.value) return false
    const q = search.value.trim().toLowerCase()
    return !q || f.name.toLowerCase().includes(q) || f.code.toLowerCase().includes(q)
  }),
)

onMounted(loadOverview)
</script>

<template>
  <div class="stack">
    <div class="between">
      <div>
        <h1 style="margin: 0;">Platform Super-Admin Dashboard</h1>
        <p class="muted" style="margin: 4px 0 0;">
          Control Plane: Quản lý toàn bộ Tenant (FPT, VNPT, Viettel, MobiFone...), gói thuê bao và 100 tính năng toàn nền tảng.
        </p>
      </div>
      <div class="nav-tabs">
        <button class="nav-tab" :class="{ active: activeTab === 'tenants' }" @click="activeTab = 'tenants'">
          Quản lý Tenants
        </button>
        <button class="nav-tab" :class="{ active: activeTab === 'killswitch' }" @click="activeTab = 'killswitch'">
          Kho 100 tính năng &amp; Kill-Switch
        </button>
      </div>
    </div>

    <div v-if="message" class="alert alert-success">{{ message }}</div>
    <div v-if="errorMsg" class="alert alert-danger">{{ errorMsg }}</div>

    <!-- KPI Cards -->
    <div v-if="overview" class="grid grid-4">
      <div class="card">
        <div class="stat-label">Doanh nghiệp (Tenants)</div>
        <div class="stat-value">{{ overview.stats.active_tenants }} / {{ overview.stats.total_tenants }}</div>
      </div>
      <div class="card">
        <div class="stat-label">Kho tính năng</div>
        <div class="stat-value">{{ overview.stats.total_features }}</div>
      </div>
      <div class="card">
        <div class="stat-label">Đang bị Kill-Switch</div>
        <div class="stat-value" :style="{ color: overview.stats.globally_disabled_features ? 'var(--danger)' : 'var(--success)' }">
          {{ overview.stats.globally_disabled_features }}
        </div>
      </div>
      <div class="card">
        <div class="stat-label">Doanh thu ước tính / tháng</div>
        <div class="stat-value" style="font-size: 22px;">{{ formatVnd(overview.stats.total_mrr_vnd) }}</div>
      </div>
    </div>

    <!-- TAB 1: TENANTS + TENANT FEATURE MATRIX -->
    <template v-if="activeTab === 'tenants' && overview">
      <div class="card stack">
        <div class="between">
          <h2 style="margin: 0; font-size: 18px;">Danh sách Khách hàng Doanh nghiệp (Tenants)</h2>
          <form class="flex" @submit.prevent="createTenant">
            <input v-model="newSlug" class="input" placeholder="slug (vd: cmc)" required style="width: 130px;" />
            <input v-model="newName" class="input" placeholder="Tên công ty (vd: CMC Corp)" required style="width: 190px;" />
            <select v-model="newPlan" class="select">
              <option value="free">Free (10)</option>
              <option value="medium">Medium (20)</option>
              <option value="pro">Pro (40)</option>
            </select>
            <button class="btn btn-primary" type="submit" :disabled="creating">+ Thêm Tenant</button>
          </form>
        </div>

        <div style="overflow-x: auto;">
          <table>
            <thead>
              <tr>
                <th>Doanh nghiệp</th>
                <th>Gói thuê bao</th>
                <th>Sở hữu / Đang bật</th>
                <th>Add-on lẻ</th>
                <th>Cước/tháng</th>
                <th>Trạng thái</th>
                <th>Hành động</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="t in overview.tenants" :key="t.id">
                <td>
                  <strong>{{ t.name }}</strong>
                  <div class="muted" style="font-size: 12px;">slug: {{ t.slug }} · admin@{{ t.slug }}.local</div>
                </td>
                <td>
                  <select
                    class="select"
                    style="padding: 4px 8px; font-size: 13px;"
                    :value="t.plan_code"
                    @change="changeTenantPlan(t, ($event.target as HTMLSelectElement).value)"
                  >
                    <option v-for="p in overview.plans" :key="p.code" :value="p.code">
                      {{ p.name }} ({{ p.feature_count }})
                    </option>
                  </select>
                </td>
                <td>
                  <span class="badge badge-primary">{{ t.entitled_count }} / 100 sở hữu</span>
                  <span class="badge badge-success" style="margin-left: 4px;">{{ t.active_count }} bật</span>
                </td>
                <td>{{ t.addon_count }}</td>
                <td><strong>{{ formatVnd(t.monthly_vnd) }}</strong></td>
                <td>
                  <span class="badge" :class="t.is_active ? 'badge-success' : 'badge-danger'">
                    {{ t.is_active ? 'Hoạt động' : 'Đang khóa' }}
                  </span>
                </td>
                <td class="flex">
                  <button class="btn btn-sm btn-primary" @click="openTenantMatrix(t)">
                    Quản lý 100 tính năng
                  </button>
                  <button class="btn btn-sm" @click="toggleTenantActive(t)">
                    {{ t.is_active ? 'Khóa' : 'Mở khóa' }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Selected Tenant 100-Feature Matrix -->
      <div v-if="selectedTenant" class="card stack">
        <div class="between">
          <div>
            <h3 style="margin: 0;">Ma trận 100 tính năng — {{ selectedTenant.name }}</h3>
            <span class="muted">
              Cấp/gỡ add-on lẻ hoặc bật/tắt trực tiếp cho {{ selectedTenant.name }} (hiệu lực ngay lập tức).
            </span>
          </div>
          <button class="btn btn-sm" @click="selectedTenant = null">Đóng bảng</button>
        </div>

        <div class="flex">
          <input v-model="search" class="input" placeholder="Tìm mã hoặc tên tính năng..." style="flex: 1; min-width: 220px;" />
          <select v-model="categoryFilter" class="select">
            <option v-for="cat in categories" :key="cat" :value="cat">
              {{ cat === 'ALL' ? 'Tất cả 10 danh mục' : cat }}
            </option>
          </select>
        </div>

        <div style="max-height: 460px; overflow-y: auto; border: 1px solid var(--border); border-radius: 8px;">
          <table>
            <thead>
              <tr>
                <th>Tính năng</th>
                <th>Nguồn quyền</th>
                <th>Trạng thái thực tế</th>
                <th>Cấp/Gỡ Add-on</th>
                <th>Bật / Tắt</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="f in filteredTenantFeatures" :key="f.code">
                <td>
                  <strong>{{ f.name }}</strong>
                  <span v-if="f.is_live_module" class="badge badge-warning" style="margin-left: 6px;">Chạy thật</span>
                  <div class="muted" style="font-size: 12px;">{{ f.code }} · {{ f.category }}</div>
                </td>
                <td>
                  <span v-if="f.in_plan" class="badge badge-primary">Trong gói {{ selectedTenant.plan_name }}</span>
                  <span v-else-if="f.is_addon_purchased" class="badge badge-success">Đã mua Add-on</span>
                  <span v-else class="badge badge-muted">Chưa sở hữu</span>
                </td>
                <td>
                  <span v-if="!f.global_enabled" class="badge badge-danger">Kill-Switch OFF</span>
                  <span v-else-if="f.effective_active" class="badge badge-success">Đang bật</span>
                  <span v-else-if="f.is_entitled" class="badge badge-warning">Đang tắt</span>
                  <span v-else class="badge badge-muted">Chưa mua</span>
                </td>
                <td>
                  <button
                    v-if="!f.in_plan && !f.is_addon_purchased"
                    class="btn btn-sm btn-primary"
                    @click="updateTenantFeature(f, { is_addon_purchased: true, is_enabled: true })"
                  >
                    + Cấp Add-on
                  </button>
                  <button
                    v-else-if="f.is_addon_purchased"
                    class="btn btn-sm"
                    @click="updateTenantFeature(f, { is_addon_purchased: false })"
                  >
                    Gỡ Add-on
                  </button>
                  <span v-else class="muted">—</span>
                </td>
                <td>
                  <label v-if="f.is_entitled" class="toggle">
                    <input
                      type="checkbox"
                      :checked="f.is_enabled"
                      @change="updateTenantFeature(f, { is_enabled: ($event.target as HTMLInputElement).checked })"
                    />
                    <span>{{ f.is_enabled ? 'ON' : 'OFF' }}</span>
                  </label>
                  <span v-else class="muted">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <!-- TAB 2: GLOBAL KILL-SWITCH -->
    <div v-if="activeTab === 'killswitch'" class="card stack">
      <div class="between">
        <div>
          <h2 style="margin: 0; font-size: 18px;">Kho 100 tính năng &amp; Global Kill-Switch</h2>
          <p class="muted" style="margin: 4px 0 0;">
            Gạt tắt một tính năng ở đây sẽ khóa khẩn cấp trên <strong>toàn bộ</strong> FPT, VNPT, Viettel, MobiFone (kể cả công ty đã mua).
          </p>
        </div>
        <div class="flex">
          <input v-model="search" class="input" placeholder="Tìm tính năng..." style="width: 220px;" />
          <select v-model="categoryFilter" class="select">
            <option v-for="cat in categories" :key="cat" :value="cat">
              {{ cat === 'ALL' ? 'Tất cả danh mục' : cat }}
            </option>
          </select>
        </div>
      </div>

      <div style="overflow-x: auto;">
        <table>
          <thead>
            <tr>
              <th>Mã &amp; Tên tính năng</th>
              <th>Danh mục</th>
              <th>Giá Add-on</th>
              <th>Tenant sở hữu / bật</th>
              <th>Global Kill-Switch</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="f in filteredGlobalFeatures" :key="f.code">
              <td>
                <strong>{{ f.name }}</strong>
                <span v-if="f.is_live_module" class="badge badge-warning" style="margin-left: 6px;">Chạy thật</span>
                <div class="muted" style="font-size: 12px;">{{ f.code }}</div>
              </td>
              <td><span class="badge badge-muted">{{ f.category }}</span></td>
              <td>{{ formatVnd(f.addon_price_vnd) }}</td>
              <td>{{ f.entitled_tenants }} sở hữu · <strong>{{ f.active_tenants }}</strong> đang bật</td>
              <td>
                <button
                  class="btn btn-sm"
                  :class="f.global_enabled ? 'btn-success' : 'btn-danger'"
                  @click="toggleGlobalKillSwitch(f)"
                >
                  {{ f.global_enabled ? 'GLOBAL ON' : 'KILL-SWITCH OFF' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>
