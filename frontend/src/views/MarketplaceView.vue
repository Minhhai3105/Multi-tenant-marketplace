<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, ApiError, formatVnd, type PlanInfo, type ResolvedFeature } from '../api'

const props = defineProps<{ token: string }>()
const emit = defineEmits<{ openWorkspace: [] }>()

const tenant = ref<{
  id: string
  slug: string
  name: string
  plan_code: string
  plan_name: string
  entitled_count: number
  active_count: number
  addon_count: number
} | null>(null)
const plans = ref<PlanInfo[]>([])
const features = ref<ResolvedFeature[]>([])

const search = ref('')
const categoryFilter = ref('ALL')
const statusFilter = ref<'ALL' | 'LIVE' | 'ACTIVE' | 'ENTITLED' | 'UNOWNED'>('ALL')
const notice = ref('')
const errorMsg = ref('')

async function load() {
  errorMsg.value = ''
  try {
    const res = await api.getMarketplace(props.token)
    tenant.value = res.tenant
    plans.value = res.plans
    features.value = res.features
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : 'Lỗi tải Marketplace'
  }
}

async function selectPlan(planCode: string) {
  notice.value = ''
  await api.changePlan(props.token, planCode)
  notice.value = `Đã chuyển sang gói ${planCode.toUpperCase()}!`
  await load()
}

async function buyAddon(feat: ResolvedFeature) {
  notice.value = ''
  await api.purchaseAddon(props.token, feat.code)
  notice.value = `Đã mua và kích hoạt tính năng "${feat.name}"!`
  await load()
}

async function cancelAddon(feat: ResolvedFeature) {
  notice.value = ''
  await api.removeAddon(props.token, feat.code)
  notice.value = `Đã gỡ add-on "${feat.name}".`
  await load()
}

async function onToggle(feat: ResolvedFeature, enabled: boolean) {
  notice.value = ''
  await api.toggleFeature(props.token, feat.code, enabled)
  notice.value = enabled ? `Đã BẬT "${feat.name}"` : `Đã TẮT "${feat.name}" (vẫn giữ quyền sở hữu)`
  await load()
}

const categories = computed(() => ['ALL', ...Array.from(new Set(features.value.map((f) => f.category)))])

const filteredFeatures = computed(() =>
  features.value.filter((f) => {
    if (categoryFilter.value !== 'ALL' && f.category !== categoryFilter.value) return false
    if (statusFilter.value === 'LIVE' && !f.is_live_module) return false
    if (statusFilter.value === 'ACTIVE' && !f.effective_active) return false
    if (statusFilter.value === 'ENTITLED' && !f.is_entitled) return false
    if (statusFilter.value === 'UNOWNED' && f.is_entitled) return false
    const q = search.value.trim().toLowerCase()
    return !q || f.name.toLowerCase().includes(q) || f.code.toLowerCase().includes(q)
  }),
)

onMounted(load)
</script>

<template>
  <div class="stack">
    <div v-if="tenant" class="between">
      <div>
        <h1 style="margin: 0;">Chợ Tính năng — {{ tenant.name }}</h1>
        <p class="muted" style="margin: 4px 0 0;">
          Gói hiện tại: <strong>{{ tenant.plan_name }}</strong> · Đang sở hữu <strong>{{ tenant.entitled_count }}/100</strong> tính năng (<strong>{{ tenant.active_count }}</strong> đang bật, <strong>{{ tenant.addon_count }}</strong> mua lẻ).
        </p>
      </div>
      <button class="btn btn-primary" @click="emit('openWorkspace')">
        Mở Workspace thử các tính năng đang bật →
      </button>
    </div>

    <div v-if="notice" class="alert alert-success">{{ notice }}</div>
    <div v-if="errorMsg" class="alert alert-danger">{{ errorMsg }}</div>

    <!-- 3 Subscription Plans -->
    <div class="grid grid-3">
      <div
        v-for="p in plans"
        :key="p.code"
        class="card stack"
        :style="{ borderColor: p.is_current ? 'var(--primary)' : 'var(--border)', borderWidth: p.is_current ? '2px' : '1px' }"
      >
        <div class="between">
          <strong style="font-size: 18px;">Gói {{ p.name }}</strong>
          <span v-if="p.is_current" class="badge badge-primary">Đang sử dụng</span>
        </div>
        <div style="font-size: 22px; font-weight: 800;">
          {{ formatVnd(p.price_vnd) }}<span v-if="p.price_vnd > 0" class="muted">/tháng</span>
        </div>
        <div class="muted">{{ p.description }}</div>
        <div><span class="badge badge-success">Mở sẵn {{ p.feature_count }} tính năng</span></div>
        <button
          class="btn"
          :class="p.is_current ? '' : 'btn-primary'"
          :disabled="p.is_current"
          @click="selectPlan(p.code)"
        >
          {{ p.is_current ? 'Gói hiện tại' : `Chuyển sang ${p.name}` }}
        </button>
      </div>
    </div>

    <!-- 100-Feature Marketplace Catalog -->
    <div class="card stack">
      <div class="between">
        <h2 style="margin: 0; font-size: 18px;">Kho 100 tính năng (Marketplace)</h2>
        <span class="muted">Hiển thị {{ filteredFeatures.length }} / {{ features.length }} tính năng</span>
      </div>

      <div class="flex">
        <input v-model="search" class="input" placeholder="Tìm tính năng (vd: csv, crm, ai...)" style="flex: 1; min-width: 220px;" />
        <select v-model="categoryFilter" class="select">
          <option v-for="cat in categories" :key="cat" :value="cat">
            {{ cat === 'ALL' ? 'Tất cả 10 danh mục' : cat }}
          </option>
        </select>
        <select v-model="statusFilter" class="select">
          <option value="ALL">Tất cả trạng thái</option>
          <option value="LIVE">Chỉ 4 module chạy thật</option>
          <option value="ACTIVE">Đang bật</option>
          <option value="ENTITLED">Đã sở hữu</option>
          <option value="UNOWNED">Chưa mua</option>
        </select>
      </div>

      <div class="grid grid-3">
        <div
          v-for="f in filteredFeatures"
          :key="f.code"
          class="card stack"
          style="padding: 14px; gap: 8px;"
          :style="{ background: f.effective_active ? '#fff' : 'var(--surface-subtle)' }"
        >
          <div class="between">
            <span class="badge badge-muted">{{ f.category }}</span>
            <span v-if="f.is_live_module" class="badge badge-warning">Module chạy thật</span>
          </div>

          <div>
            <strong>{{ f.name }}</strong>
            <div class="muted" style="font-size: 12px;">{{ f.code }}</div>
          </div>

          <div class="flex" style="gap: 6px;">
            <span v-if="!f.global_enabled" class="badge badge-danger">Platform Admin tạm tắt</span>
            <span v-else-if="f.in_plan" class="badge badge-primary">Trong gói</span>
            <span v-else-if="f.is_addon_purchased" class="badge badge-success">Đã mua lẻ</span>
            <span v-else class="badge badge-muted">Mua lẻ: {{ formatVnd(f.addon_price_vnd) }}</span>
          </div>

          <div class="between" style="margin-top: auto; padding-top: 6px; border-top: 1px solid var(--border);">
            <template v-if="f.is_entitled">
              <label class="toggle">
                <input
                  type="checkbox"
                  :checked="f.is_enabled"
                  :disabled="!f.global_enabled"
                  @change="onToggle(f, ($event.target as HTMLInputElement).checked)"
                />
                <span>{{ f.is_enabled ? 'Đang BẬT' : 'Đang TẮT' }}</span>
              </label>
              <button v-if="f.is_addon_purchased && !f.in_plan" class="btn btn-sm" @click="cancelAddon(f)">
                Gỡ Add-on
              </button>
            </template>
            <template v-else>
              <span class="muted" style="font-size: 12px;">Gói tối thiểu: {{ f.min_plan }}</span>
              <button class="btn btn-sm btn-primary" @click="buyAddon(f)">+ Mua lẻ</button>
            </template>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
