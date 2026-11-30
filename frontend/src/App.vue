<script setup lang="ts">
import { ref } from 'vue'
import { api, ApiError, type UserSession } from './api'
import AdminView from './views/AdminView.vue'
import MarketplaceView from './views/MarketplaceView.vue'
import WorkspaceView from './views/WorkspaceView.vue'

const session = ref<UserSession | null>(null)
const activeTab = ref<'workspace' | 'marketplace'>('marketplace')
const email = ref('admin@fpt.local')
const password = ref('demo1234')
const loading = ref(false)
const errorMsg = ref('')

const demoAccounts = [
  { label: 'Platform Super Admin', email: 'admin@platform.local', tag: 'Control Plane · 100 tính năng' },
  { label: 'FPT Corporation', email: 'admin@fpt.local', tag: 'Gói Pro · 50 tính năng' },
  { label: 'VNPT Group', email: 'admin@vnpt.local', tag: 'Gói Medium · 20 tính năng' },
  { label: 'Viettel Telecom', email: 'admin@viettel.local', tag: 'Gói Free · 10 tính năng' },
  { label: 'MobiFone', email: 'admin@mobifone.local', tag: 'Gói Medium + Add-on · 25 tính năng' },
]

async function signIn(targetEmail = email.value, targetPassword = password.value) {
  loading.value = true
  errorMsg.value = ''
  try {
    session.value = await api.login(targetEmail, targetPassword)
    activeTab.value = 'marketplace'
  } catch (err) {
    errorMsg.value = err instanceof ApiError ? err.message : 'Không kết nối được tới Backend API'
  } finally {
    loading.value = false
  }
}

function logout() {
  session.value = null
  errorMsg.value = ''
}
</script>

<template>
  <!-- Login Screen -->
  <div v-if="!session" class="container" style="max-width: 780px; padding-top: 48px;">
    <div class="card stack">
      <div>
        <span class="badge badge-primary">Multi-Tenant SaaS Demo</span>
        <h1 style="margin: 8px 0 4px;">Multi-Tenant Feature Marketplace</h1>
        <p class="muted" style="margin: 0;">
          FastAPI + PostgreSQL Row-Level Security (RLS) + 100-Feature Marketplace + Platform Admin Dashboard
        </p>
      </div>

      <div v-if="errorMsg" class="alert alert-danger">{{ errorMsg }}</div>

      <div>
        <div class="stat-label" style="margin-bottom: 10px;">Chọn nhanh tài khoản mẫu (mật khẩu: demo1234)</div>
        <div class="grid grid-2">
          <button
            v-for="acc in demoAccounts"
            :key="acc.email"
            class="card"
            style="text-align: left; cursor: pointer; padding: 14px;"
            :disabled="loading"
            @click="signIn(acc.email, 'demo1234')"
          >
            <div class="between">
              <strong>{{ acc.label }}</strong>
              <span class="badge" :class="acc.email.includes('platform') ? 'badge-danger' : 'badge-primary'">
                {{ acc.email.includes('platform') ? 'Admin' : 'Tenant' }}
              </span>
            </div>
            <div class="muted" style="margin-top: 4px;">{{ acc.tag }}</div>
            <div class="muted" style="font-size: 12px; margin-top: 2px;">{{ acc.email }}</div>
          </button>
        </div>
      </div>

      <hr style="border: none; border-top: 1px solid var(--border); margin: 4px 0;" />

      <form class="flex" @submit.prevent="signIn()">
        <input v-model="email" class="input" type="email" placeholder="Email (vd: admin@fpt.local)" required style="flex: 1; min-width: 200px;" />
        <input v-model="password" class="input" type="password" placeholder="Mật khẩu" required style="width: 160px;" />
        <button class="btn btn-primary" type="submit" :disabled="loading">
          {{ loading ? 'Đang đăng nhập...' : 'Đăng nhập' }}
        </button>
      </form>
    </div>
  </div>

  <!-- Authenticated Shell -->
  <div v-else>
    <header class="topbar">
      <div class="topbar-inner">
        <div class="brand">
          <span>Multi-Tenant Marketplace</span>
          <span v-if="session.user.is_platform_admin" class="badge badge-danger">Platform Super-Admin</span>
          <span v-else-if="session.user.tenant" class="badge badge-primary">
            {{ session.user.tenant.name }}
          </span>
        </div>

        <nav v-if="!session.user.is_platform_admin" class="nav-tabs">
          <button
            class="nav-tab"
            :class="{ active: activeTab === 'marketplace' }"
            @click="activeTab = 'marketplace'"
          >
            Chợ 100 tính năng &amp; Gói
          </button>
          <button
            class="nav-tab"
            :class="{ active: activeTab === 'workspace' }"
            @click="activeTab = 'workspace'"
          >
            Workspace (RLS &amp; 403 Gate)
          </button>
        </nav>

        <div class="flex">
          <select
            class="select"
            style="font-size: 12px; padding: 5px 8px;"
            :value="session.user.email"
            @change="signIn(($event.target as HTMLSelectElement).value, 'demo1234')"
          >
            <option v-for="acc in demoAccounts" :key="acc.email" :value="acc.email">
              Chuyển nhanh: {{ acc.label }}
            </option>
          </select>
          <button class="btn btn-sm" @click="logout">Đăng xuất</button>
        </div>
      </div>
    </header>

    <main class="container">
      <AdminView v-if="session.user.is_platform_admin" :token="session.access_token" />
      <MarketplaceView
        v-else-if="activeTab === 'marketplace'"
        :token="session.access_token"
        @open-workspace="activeTab = 'workspace'"
      />
      <WorkspaceView
        v-else
        :token="session.access_token"
        @open-marketplace="activeTab = 'marketplace'"
      />
    </main>
  </div>
</template>
