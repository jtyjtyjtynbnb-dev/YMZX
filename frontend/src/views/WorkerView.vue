<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { workerApi } from '@/api/worker'
import { usePolling } from '@/composables/usePolling'
import { useToastStore } from '@/stores/toast'
import { fmt } from '@/utils/format'
import PageHeader from '@/components/ui/PageHeader.vue'

const toast = useToastStore()
const region = ref('Region-1')
const sensor = ref({})
const vitals = ref([])
const alerts = ref([])
const language = ref('zh-CN')
const loading = ref(false)
const error = ref('')

const I18N = {
  'zh-CN': {
    evac: '逃生提示：沿上风向撤离至集合点，佩戴呼吸防护装备。',
    normal: '正常',
    warn: '注意',
    danger: '危险'
  },
  ug: {
    evac: 'قاچىش ئەسكەرتمىسى: شامال يۇقىرى يۆنىلىشى بويىچە چېكىنىپ، يىغىلىش نۇقتىسىغا بېرىڭ. نەپەس قوغداش جابدۇقىنى چوقۇم تاقاڭ.',
    normal: 'نورمال',
    warn: 'دىققەت',
    danger: 'خەتەر'
  }
}

const status = computed(() => {
  const ch4 = Number(sensor.value.methane_ppm || 0)
  const h2s = Number(sensor.value.hydrogen_sulfide_ppm || 0)
  const vital = vitals.value[0] || {}
  const hr = Number(vital.heart_rate_bpm || 0)
  const sys = Number(vital.systolic_bp || 0)
  const vitalBad = (hr && (hr > 120 || hr < 45)) || (sys && (sys > 160 || sys < 85))
  if (h2s > 10) return 'danger'
  if (ch4 > 3 || h2s > 5 || vitalBad) return 'warn'
  return 'normal'
})

const statusLabel = computed(() => I18N[language.value][status.value])
const evacText = computed(() => I18N[language.value].evac)
const rows = computed(() => [
  ['甲烷 ppm', sensor.value.methane_ppm],
  ['H₂S ppm', sensor.value.hydrogen_sulfide_ppm],
  ['CO₂ ppm', sensor.value.co2_ppm],
  ['温度 °C', sensor.value.temperature_c],
  ['湿度 %', sensor.value.humidity_pct],
  ['心率 / 收缩压', vitals.value[0] ? `${vitals.value[0].heart_rate_bpm} / ${vitals.value[0].systolic_bp}` : null]
])

const regionAlerts = computed(() =>
  alerts.value
    .filter((a) => {
      try {
        const payload = typeof a.payload === 'string' ? JSON.parse(a.payload) : a.payload
        return !payload || !payload.region || payload.region === region.value
      } catch {
        return true
      }
    })
    .slice(0, 3)
)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [readings, vitalRows, alertRows] = await Promise.all([
      workerApi.readings(region.value),
      workerApi.vitals(region.value),
      workerApi.alerts()
    ])
    sensor.value = (readings || [])[0] || {}
    vitals.value = vitalRows || []
    alerts.value = alertRows || []
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}

async function seedVitals() {
  try {
    const res = await workerApi.seedVitals()
    toast.push(`已写入 ${res.seeded} 条演示体征`)
    load()
  } catch (err) {
    toast.error(`写入失败：${err.message}`)
  }
}

function speak() {
  if (!('speechSynthesis' in window)) {
    toast.error('当前浏览器不支持语音播报')
    return
  }
  window.speechSynthesis.cancel()
  const utter = new SpeechSynthesisUtterance(evacText.value)
  const voices = window.speechSynthesis.getVoices() || []
  const match = voices.find((v) => (language.value === 'ug' ? /ug/i.test(v.lang) : /zh/i.test(v.lang)))
  if (language.value === 'ug' && !match) {
    toast.error('未找到维吾尔语语音，请改用中文播报')
    return
  }
  if (match) utter.voice = match
  utter.lang = language.value === 'ug' ? 'ug-CN' : 'zh-CN'
  window.speechSynthesis.speak(utter)
}

usePolling(load, 15000)
onBeforeUnmount(() => window.speechSynthesis && window.speechSynthesis.cancel())
</script>

<template>
  <div class="worker-wrap">
    <PageHeader title="工人安全" description="区域环境读数、体征与撤离提示；语音播报依赖浏览器 / 系统语音。">
      <template #actions>
        <button type="button" class="secondary" @click="seedVitals">写入演示体征</button>
      </template>
    </PageHeader>

    <div v-if="error" class="panel"><p class="muted">读取失败：{{ error }}</p></div>

    <div v-else class="card">
      <div class="toolbar" style="margin-bottom: 0">
        <label for="w-region" class="hint">区域</label>
        <input id="w-region" v-model="region" type="text" style="max-width: 180px" @keydown.enter="load" />
        <button type="button" class="primary" :disabled="loading" @click="load">刷新读数</button>
        <span class="spacer"></span>
        <select v-model="language" style="max-width: 180px">
          <option value="zh-CN">中文播报</option>
          <option value="ug">维吾尔语播报</option>
        </select>
        <button type="button" class="secondary" @click="speak">播报撤离提示</button>
      </div>

      <div class="worker-status">
        <div class="label">当前区域状态</div>
        <div class="value" :class="status">{{ statusLabel }}</div>
      </div>

      <div class="worker-rows">
        <div v-for="[label, value] in rows" :key="label" class="wrow">
          <span class="k">{{ label }}</span>
          <span class="v">{{ fmt(value) }}</span>
        </div>
      </div>

      <div v-for="(alert, i) in regionAlerts" :key="i" class="worker-alert">
        告警：{{ alert.severity }} · {{ alert.recommendation || alert.parameter || '' }}
      </div>

      <div class="worker-evac" :class="{ rtl: language === 'ug' }">{{ evacText }}</div>
      <p class="hint">维吾尔语播报需要系统安装「维吾尔语(中国)」语音；未安装时会提示改用中文。</p>
    </div>
  </div>
</template>
