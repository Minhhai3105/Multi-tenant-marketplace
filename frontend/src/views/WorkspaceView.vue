<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, ApiError, type ResolvedFeature, type WorkspaceItem } from '../api'

const props = defineProps<{ token: string }>()
const emit = defineEmits<{ openMarketplace: [] }>()

const tenantName = ref('')
const features = ref<ResolvedFeature[]>([])
const tasks = ref<WorkspaceItem[]>([])
const crmItems = ref<WorkspaceItem[]>([])
const analytics = ref<{ tenant_name: string; total_items: number; tasks_count: number; crm_count: number } | null>(null)
const csvPreview = ref('')
const rlsOutput = ref('')
const gateProbeOutput = ref('')

const taskTitle = ref('')
const taskDetails = ref('')
const crmTitle = ref('')
const crmDetails = ref('')

const activeCodes = computed(
  () => new Set(features.value.filter((f) => f.effective_active).map((f) => f.code)),
)
const liveModules = computed(() => features.value.filter((f) => f.is_live_module))

async function loadWorkspace() {
  const mp = await api.getMarketplace(props.token)
  tenantName.value = mp.tenant.name
  features.value = mp.features

  tasks.value = activeCodes.value.has('tasks.core') ? await api.listTasks(props.token) : []
  crmItems.value = activeCodes.value.has('crm.contacts') ? await api.listCrm(props.token) : []
  analytics.value = activeCodes.value.has('analytics.dashboard')
    ? await api.getAnalytics(props.token)
    : null
  csvPreview.value = ''
}

async function addTask() {
  if (!taskTitle.value.trim()) return
  await api.createTask(props.token, taskTitle.value, taskDetails.value)
  taskTitle.value = ''
  taskDetails.value = ''
  await loadWorkspace()
}

async function addCrm() {
  if (!crmTitle.value.trim()) return
  await api.createCrm(props.token, crmTitle.value, crmDetails.value)
  crmTitle.value = ''
  crmDetails.value = ''
  await loadWorkspace()
}

async function runExportCsv() {
  csvPreview.value = await api.exportCsv(props.token)
}

async function runRlsProof() {
  const res = await api.rlsProof(props.token)
  rlsOutput.value = JSON.stringify(res, null, 2)
}

async function probeApiDirectly(code: string) {
  gateProbeOutput.value = 'Đang gọi Backend API...'
  try {
    if (code === 'tasks.core') {
      const data = await api.listTasks(props.token)
      gateProbeOutput.value = `HTTP 200 OK (tasks.core) -> Trả về ${data.length} bản ghi của ${tenantName.value}`
    } else if (code === 'crm.contacts') {
      const data = await api.listCrm(props.token)
      gateProbeOutput.value = `HTTP 200 OK (crm.contacts) -> Trả về ${data.length} khách hàng của ${tenantName.value}`
    } else if (code === 'analytics.dashboard') {
      const data = await api.getAnalytics(props.token)
      gateProbeOutput.value = `HTTP 200 OK (analytics.dashboard) -> ${JSON.stringify(data)}`
    } else if (code === 'reports.export_csv') {
      const csv = await api.exportCsv(props.token)
      gateProbeOutput.value = `HTTP 200 OK (reports.export_csv) ->\n${csv}`
    }
  } catch (err) {
    if (err instanceof ApiError) {
      gateProbeOutput.value = `BỊ BACKEND CHẶN — HTTP ${err.status} Forbidden:\n${JSON.stringify(err.detail, null, 2)}`
    } else {
      gateProbeOutput.value = String(err)
    }
  }
}

onMounted(loadWorkspace)
</script>

<template>
  <div class="stack">
    <div class="between">
      <div>
        <h1 style="margin: 0;">Workspace — {{ tenantName }}</h1>
        <p class="muted" style="margin: 4px 0 0;">
          Các module dưới đây tự ẩn/hiện theo quyền trên Marketplace, và mọi dữ liệu đều được cô lập bởi PostgreSQL RLS.
        </p>
      </div>
      <button class="btn" @click="emit('openMarketplace')">← Quay lại Marketplace bật/tắt tính năng</button>
    </div>

    <!-- 4 Live Modules Status Bar + Direct 403 Gate Tester -->
    <div class="grid grid-4">
      <div v-for="m in liveModules" :key="m.code" class="card stack" style="padding: 14px; gap: 8px;">
        <div class="between">
          <strong>{{ m.name }}</strong>
          <span class="badge" :class="m.effective_active ? 'badge-success' : 'badge-danger'">
            {{ m.effective_active ? 'Đang mở' : 'Đang khóa' }}
          </span>
        </div>
        <div class="muted" style="font-size: 12px;">{{ m.code }}</div>
        <button class="btn btn-sm" @click="probeApiDirectly(m.code)">
          Thử gọi API trực tiếp
        </button>
      </div>
    </div>

    <div v-if="gateProbeOutput" class="card stack">
      <div class="between">
        <strong>Kết quả gọi API trực tiếp (Backend Feature Gate)</strong>
        <button class="btn btn-sm" @click="gateProbeOutput = ''">Ẩn</button>
      </div>
      <div class="code-block">{{ gateProbeOutput }}</div>
    </div>

    <!-- Live Analytics + Export CSV -->
    <div class="grid grid-2">
      <div class="card stack">
        <div class="between">
          <h3 style="margin: 0;">Analytics Dashboard</h3>
          <span class="badge" :class="activeCodes.has('analytics.dashboard') ? 'badge-success' : 'badge-muted'">
            analytics.dashboard
          </span>
        </div>
        <template v-if="analytics">
          <div class="flex" style="gap: 24px;">
            <div><div class="stat-label">Tổng bản ghi RLS</div><div class="stat-value">{{ analytics.total_items }}</div></div>
            <div><div class="stat-label">Tasks</div><div class="stat-value">{{ analytics.tasks_count }}</div></div>
            <div><div class="stat-label">Khách hàng CRM</div><div class="stat-value">{{ analytics.crm_count }}</div></div>
          </div>
        </template>
        <div v-else class="alert alert-warning">
          Tính năng <code>analytics.dashboard</code> đang tắt hoặc chưa mua. Vào Marketplace để bật!
        </div>
      </div>

      <div class="card stack">
        <div class="between">
          <h3 style="margin: 0;">Xuất dữ liệu CSV</h3>
          <span class="badge" :class="activeCodes.has('reports.export_csv') ? 'badge-success' : 'badge-muted'">
            reports.export_csv
          </span>
        </div>
        <template v-if="activeCodes.has('reports.export_csv')">
          <button class="btn btn-primary" style="align-self: flex-start;" @click="runExportCsv">
            Xuất CSV dữ liệu của {{ tenantName }}
          </button>
          <div v-if="csvPreview" class="code-block">{{ csvPreview }}</div>
        </template>
        <div v-else class="alert alert-warning">
          Tính năng <code>reports.export_csv</code> chưa được mở (thuộc gói Pro hoặc mua lẻ Add-on).
        </div>
      </div>
    </div>

    <!-- Live Tasks + CRM Modules -->
    <div class="grid grid-2">
      <div class="card stack">
        <div class="between">
          <h3 style="margin: 0;">Quản lý công việc (Tasks)</h3>
          <span class="badge" :class="activeCodes.has('tasks.core') ? 'badge-success' : 'badge-muted'">tasks.core</span>
        </div>
        <template v-if="activeCodes.has('tasks.core')">
          <form class="flex" @submit.prevent="addTask">
            <input v-model="taskTitle" class="input" placeholder="Tên công việc mới..." required style="flex: 1;" />
            <input v-model="taskDetails" class="input" placeholder="Mô tả ngắn" style="width: 150px;" />
            <button class="btn btn-primary" type="submit">+ Thêm</button>
          </form>
          <div v-for="t in tasks" :key="t.id" style="padding: 10px; border: 1px solid var(--border); border-radius: 8px;">
            <strong>{{ t.title }}</strong>
            <div class="muted">{{ t.details || 'Không có mô tả' }}</div>
          </div>
        </template>
        <div v-else class="alert alert-warning">Module <code>tasks.core</code> đang bị tắt.</div>
      </div>

      <div class="card stack">
        <div class="between">
          <h3 style="margin: 0;">Khách hàng (CRM)</h3>
          <span class="badge" :class="activeCodes.has('crm.contacts') ? 'badge-success' : 'badge-muted'">crm.contacts</span>
        </div>
        <template v-if="activeCodes.has('crm.contacts')">
          <form class="flex" @submit.prevent="addCrm">
            <input v-model="crmTitle" class="input" placeholder="Tên khách hàng..." required style="flex: 1;" />
            <input v-model="crmDetails" class="input" placeholder="Ghi chú hợp đồng" style="width: 150px;" />
            <button class="btn btn-primary" type="submit">+ Thêm</button>
          </form>
          <div v-for="c in crmItems" :key="c.id" style="padding: 10px; border: 1px solid var(--border); border-radius: 8px;">
            <strong>{{ c.title }}</strong>
            <div class="muted">{{ c.details || 'Không có ghi chú' }}</div>
          </div>
        </template>
        <div v-else class="alert alert-warning">
          Module <code>crm.contacts</code> chưa được bật (có từ gói Medium hoặc mua lẻ Add-on).
        </div>
      </div>
    </div>

    <!-- Live PostgreSQL RLS Proof -->
    <div class="card stack">
      <div class="between">
        <div>
          <h3 style="margin: 0;">Kiểm chứng trực tiếp PostgreSQL Row-Level Security (RLS)</h3>
          <p class="muted" style="margin: 4px 0 0;">
            Chạy câu lệnh <code>SELECT id, tenant_id, module, title FROM workspace_items</code> <strong>không hề có WHERE tenant_id</strong> — PostgreSQL tự lọc chỉ trả về dòng của {{ tenantName }}!
          </p>
        </div>
        <button class="btn btn-primary" @click="runRlsProof">Chạy kiểm chứng RLS</button>
      </div>
      <div v-if="rlsOutput" class="code-block">{{ rlsOutput }}</div>
    </div>
  </div>
</template>
