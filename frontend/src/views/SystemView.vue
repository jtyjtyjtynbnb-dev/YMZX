<script setup>
import { computed, onMounted, ref } from 'vue'
import { systemApi } from '@/api/system'
import { useAiConfigStore } from '@/stores/aiConfig'
import { useToastStore } from '@/stores/toast'
import PageHeader from '@/components/ui/PageHeader.vue'

const toast = useToastStore()
const ai = useAiConfigStore()
const health = ref(null)
const meta = ref(null)
const routes = ref([])
const diagnostics = ref(null)
const error = ref('')

// 诊断页只展示业务接口，过滤旧地址跳转与静态资源
const LEGACY_RULES = new Set([
  '/home', '/home/', '/map', '/map/', '/worker', '/worker/',
  '/report', '/report/', '/monitor', '/monitor/', '/dashboard', '/dashboard/'
])
const visibleRoutes = computed(() =>
  routes.value.filter(
    (route) => !LEGACY_RULES.has(route.rule) && !route.rule.startsWith('/ui/') && route.rule !== '/metrics'
  )
)

async function load() {
  error.value = ''
  try {
    const [h, m, r, d] = await Promise.all([
      systemApi.health(),
      systemApi.meta(),
      systemApi.routes(),
      systemApi.diagnostics()
    ])
    health.value = h
    meta.value = m
    routes.value = r.routes || []
    diagnostics.value = d
  } catch (err) {
    error.value = err.message
    toast.error(`诊断信息加载失败：${err.message}`)
  }
}

onMounted(() => {
  load()
  ai.reload().catch(() => {})
})

async function refreshAll() {
  await load()
  await reloadAi()
}

function profileTone(profile) {
  if (profile.status === 'ready') return 'normal'
  if (profile.status === 'disabled') return 'unknown'
  return 'attention'
}

function aiStatusTone() {
  const effective = ai.config?.effective
  if (!effective?.available || ai.config?.mode === 'off') return 'unknown'
  return 'normal'
}

function aiStatusLabel() {
  if (ai.config?.mode === 'off') return '大模型已关闭'
  return ai.config?.effective?.available ? '大模型已就绪' : '未配置 · 规则引擎'
}

function sourceLabel(source) {
  return { saved: '界面配置', env: '环境变量', none: '未配置' }[source] || '未配置'
}

async function reloadAi() {
  try {
    await ai.reload()
  } catch {
    // 错误已记录在 store.error，页面展示即可
  }
}
</script>

<template>
  <div>
    <PageHeader title="系统诊断" description="服务版本、数据状态、接口清单与自检结果；接口错误会带 X-Request-ID 便于定位。">
      <template #actions>
        <button type="button" class="secondary" @click="refreshAll">刷新</button>
      </template>
    </PageHeader>

    <div v-if="error" class="panel"><p class="muted">加载失败：{{ error }}</p></div>

    <template v-else>
      <div class="grid-2">
        <div class="card">
          <h2>服务</h2>
          <table>
            <tbody>
              <tr><td class="muted">健康状态</td><td>{{ health?.status || '—' }}</td></tr>
              <tr><td class="muted">AI 提供商</td><td>{{ meta?.llm_provider_label || health?.llm_provider_resolved || '未配置' }}</td></tr>
              <tr><td class="muted">AI 模型</td><td>{{ meta?.llm_model || '—' }}</td></tr>
              <tr><td class="muted">AI 配置来源</td><td>{{ meta?.llm_source || '—' }} · {{ meta?.llm_profiles ?? 0 }} 份档案</td></tr>
              <tr><td class="muted">应用版本</td><td>{{ meta?.version || '—' }}</td></tr>
              <tr><td class="muted">Python</td><td>{{ meta?.python || '—' }}</td></tr>
              <tr><td class="muted">数据库</td><td>{{ meta?.database || '—' }}</td></tr>
              <tr><td class="muted">启动时间</td><td>{{ meta?.started_at || '—' }}</td></tr>
            </tbody>
          </table>
        </div>

        <div class="card">
          <h2>数据概览</h2>
          <div class="kpi-grid" style="margin: 0">
            <div class="kpi"><div class="label">传感器读数</div><div class="value">{{ meta?.counts?.sensor_readings ?? '—' }}</div></div>
            <div class="kpi"><div class="label">告警</div><div class="value">{{ meta?.counts?.alerts ?? '—' }}</div></div>
            <div class="kpi"><div class="label">分析报告</div><div class="value">{{ meta?.counts?.analysis_reports ?? '—' }}</div></div>
            <div class="kpi"><div class="label">体征记录</div><div class="value">{{ meta?.counts?.worker_vitals ?? '—' }}</div></div>
          </div>
        </div>
      </div>

      <div class="panel ai-system-panel" style="margin-top: 16px">
        <div class="ai-system-head">
          <h2>AI 模型配置</h2>
          <div class="ai-system-actions">
            <span class="badge" :class="aiStatusTone()">{{ aiStatusLabel() }}</span>
            <button type="button" class="primary" @click="ai.openDialog()">打开 AI 配置窗口</button>
          </div>
        </div>
        <p class="hint">
          支持同时保存多份 AI 配置（不同厂商 / 不同模型），按「优先档案」调用，失败自动回退；
          全部不可用时回退规则引擎。密钥仅保存在本机，接口只返回掩码。
        </p>
        <div v-if="!ai.config" class="empty">
          {{ ai.loading ? '正在读取 AI 配置…' : 'AI 配置暂未加载' }}
          <button v-if="!ai.loading" type="button" class="secondary" @click="reloadAi">重试</button>
        </div>
        <template v-else>
          <div class="ai-system-effective">
            <span class="badge" :class="aiStatusTone()">
              {{ ai.config.mode === 'off' ? '已关闭' : ai.config.effective?.available ? '生效中' : '规则引擎' }}
            </span>
            <span v-if="ai.config.effective?.available && ai.config.mode !== 'off'">
              当前生效：{{ ai.config.effective.provider_label }} · {{ ai.config.effective.model }}
              <span class="faint">（{{ sourceLabel(ai.config.effective.source) }}）</span>
            </span>
            <span v-else class="faint">当前没有可用 AI 配置，分析接口使用本地规则。</span>
          </div>
          <div class="ai-system-grid">
            <div v-for="profile in ai.profiles" :key="profile.id" class="ai-system-profile">
              <div class="ai-system-profile-top">
                <span class="name">{{ profile.name }}</span>
                <span class="badge" :class="profileTone(profile)">{{ profile.status_label }}</span>
              </div>
              <div class="faint">{{ profile.preset_label }} · {{ profile.model }}</div>
              <div class="faint">
                {{ profile.id === ai.config.active_id ? '优先档案' : profile.enabled ? '回退档案' : '已停用' }}
                · 密钥：{{ sourceLabel(profile.api_key_source) }}
              </div>
            </div>
            <div v-if="!ai.profiles.length" class="empty">
              尚无界面配置{{ ai.config.effective?.available ? '，当前使用环境变量密钥' : '' }}。
            </div>
          </div>
          <div class="ai-supported">
            <span class="ai-supported-label">支持的 AI（{{ ai.catalog.length }}）</span>
            <span
              v-for="item in ai.catalog"
              :key="item.preset"
              class="badge support"
              :class="`support-${item.support}`"
              :title="item.note"
            >
              {{ item.label }}
            </span>
          </div>
          <p class="faint mono ai-config-path">{{ ai.config.config_path }}</p>
        </template>
      </div>

      <div class="panel" style="margin-top: 16px">
        <h2>自检</h2>
        <div class="alarm-list">
          <div v-for="check in diagnostics?.checks || []" :key="check.name" class="alarm-item">
            <span class="badge" :class="check.ok ? 'normal' : 'critical'">{{ check.ok ? '通过' : '失败' }}</span>
            <div class="meta">
              <div class="msg">{{ check.name }}</div>
              <div class="sub">{{ check.detail }}</div>
            </div>
          </div>
          <div v-if="!diagnostics?.checks?.length" class="empty">暂无自检结果</div>
        </div>
      </div>

      <div class="panel">
        <h2>接口清单</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>方法</th><th>路径</th><th>说明</th></tr></thead>
            <tbody>
              <tr v-for="route in visibleRoutes" :key="route.rule + route.methods">
                <td class="mono">{{ (route.methods || []).join(', ') }}</td>
                <td class="mono">{{ route.rule }}</td>
                <td class="muted">{{ route.summary }}</td>
              </tr>
              <tr v-if="!visibleRoutes.length"><td colspan="3" class="empty">无接口数据</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>
