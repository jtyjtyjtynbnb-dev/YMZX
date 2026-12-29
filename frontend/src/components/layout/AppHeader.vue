<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { systemApi } from '@/api/system'
import { useAiConfigStore } from '@/stores/aiConfig'
import { useToastStore } from '@/stores/toast'

const route = useRoute()
const toast = useToastStore()
const ai = useAiConfigStore()
const healthy = ref(true)
const seeding = ref(false)

const NAV = [
  { to: '/overview', label: '总览' },
  { to: '/process', label: '生产监控' },
  { to: '/map', label: '态势地图' },
  { to: '/worker', label: '工人安全' },
  { to: '/analysis', label: '威胁分析' }
]

const activePath = computed(() => route.path)

function isActive(to) {
  return to === '/overview' ? activePath.value === '/overview' : activePath.value.startsWith(to)
}

async function ping() {
  try {
    await systemApi.health()
    healthy.value = true
  } catch {
    healthy.value = false
  }
}

async function seedDemo() {
  seeding.value = true
  try {
    const d = await systemApi.seedDemo()
    toast.push(`演示数据已写入：传感器 ${d.sensor_rows_inserted || 0} 条，告警 ${d.rule_alerts_inserted || 0} 条`)
    window.dispatchEvent(new CustomEvent('demo-seeded'))
  } catch (err) {
    toast.error(`写入失败：${err.message}`)
  } finally {
    seeding.value = false
  }
}

let timer = null
onMounted(() => {
  ping()
  timer = setInterval(ping, 60000)
})
onBeforeUnmount(() => timer && clearInterval(timer))
</script>

<template>
  <header class="appbar">
    <RouterLink class="brand" to="/overview">
      <span class="brand-mark" aria-hidden="true"></span>
      <span class="brand-text">
        <span class="brand-name">YMZX</span>
        <span class="brand-sub">OILFIELD SAFETY CONSOLE</span>
      </span>
    </RouterLink>

    <nav class="nav" aria-label="主导航">
      <RouterLink
        v-for="item in NAV"
        :key="item.to"
        :to="item.to"
        :class="{ active: isActive(item.to) }"
      >
        {{ item.label }}
      </RouterLink>
    </nav>

    <div class="appbar-right">
      <RouterLink class="pill system-link" to="/system" :class="{ danger: !healthy }" title="系统诊断">
        <span class="dot"></span>
        {{ healthy ? '服务在线' : '服务异常' }}
      </RouterLink>
      <button type="button" class="secondary btn-ai" title="配置大模型与多 AI 接入" @click="ai.openDialog()">
        <span class="ai-mark" aria-hidden="true">✦</span>
        AI 配置
      </button>
      <button type="button" class="primary btn-seed" :disabled="seeding" @click="seedDemo">
        写入演示数据
      </button>
    </div>
  </header>
</template>
