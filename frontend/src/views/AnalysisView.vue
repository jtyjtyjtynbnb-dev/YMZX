<script setup>
import { onMounted, ref } from 'vue'
import { analysisApi } from '@/api/analysis'
import { useToastStore } from '@/stores/toast'
import PageHeader from '@/components/ui/PageHeader.vue'

const toast = useToastStore()
const terrain = ref('新疆荒漠区（塔克拉玛干—高温干燥）')
const rowsText = ref('')
const output = ref('')
const lastMeta = ref('')
const busy = ref(false)
const reports = ref([])

const SAMPLE = [
  { timestamp: '2026-04-04T00:00:00Z', region: 'Region-1', sensor_id: 'S1', methane_ppm: 1.2, hydrogen_sulfide_ppm: 0.5, temperature_c: 22, humidity_pct: 45 },
  { timestamp: '2026-04-04T00:05:00Z', region: 'Region-1', sensor_id: 'S1', methane_ppm: 2.1, hydrogen_sulfide_ppm: 15, temperature_c: 22, humidity_pct: 46 }
]

function loadSample() {
  rowsText.value = JSON.stringify(SAMPLE, null, 2)
}

async function run(mode) {
  let rows
  try {
    rows = JSON.parse(rowsText.value)
  } catch (err) {
    output.value = `JSON 解析失败：${err.message}`
    return
  }
  if (!Array.isArray(rows)) {
    output.value = '需要 JSON 数组'
    return
  }
  busy.value = true
  output.value = '分析中…'
  try {
    const res = await analysisApi.analyze({ terrain: terrain.value, mode, rows, persist: mode === 'llm' })
    output.value = res.text_report || JSON.stringify(res, null, 2)
    lastMeta.value =
      mode === 'llm' && res.llm_profile
        ? `已由 ${res.llm_profile}（${res.llm_model || res.llm_provider}）生成`
        : '由本地规则引擎生成（演示模式）'
    loadReports()
  } catch (err) {
    output.value = `分析失败：${err.message}`
    toast.error('分析失败：' + err.message)
  } finally {
    busy.value = false
  }
}

async function loadReports() {
  try {
    reports.value = await analysisApi.reports(8)
  } catch (err) {
    reports.value = []
  }
}

async function openReport(report) {
  try {
    const data = await analysisApi.report(report.id)
    output.value = data.text_report || data.report || JSON.stringify(data, null, 2)
  } catch (err) {
    toast.error(`读取报告失败：${err.message}`)
  }
}

onMounted(loadReports)
</script>

<template>
  <div>
    <PageHeader title="威胁分析" description="粘贴传感器 JSON，调用规则引擎或大模型生成结构化分析与处置建议。" />

    <div class="analysis-layout">
      <div class="panel" style="margin: 0">
        <div class="toolbar">
          <label for="a-terrain" class="hint">地形标签</label>
          <input id="a-terrain" v-model="terrain" type="text" style="max-width: 320px" />
        </div>
        <textarea v-model="rowsText" class="json" placeholder='[{"timestamp":"2026-01-01T00:00:00Z","region":"Region-1","sensor_id":"S1","methane_ppm":1.2,"hydrogen_sulfide_ppm":12,"temperature_c":25,"humidity_pct":40}]'></textarea>
        <div class="toolbar" style="margin-top: 12px">
          <button type="button" class="secondary" @click="loadSample">加载示例</button>
          <button type="button" class="primary" :disabled="busy" @click="run('demo')">演示分析</button>
          <button type="button" class="secondary" :disabled="busy" @click="run('llm')">大模型分析</button>
        </div>
        <p class="hint">{{ lastMeta }}</p>
      </div>

      <div class="panel" style="margin: 0">
        <h2>分析报告</h2>
        <pre class="report-out">{{ output || '尚未生成报告。' }}</pre>
        <h2 style="margin-top: 20px">最近报告</h2>
        <div class="hint">
          <div
            v-for="report in reports"
            :key="report.id"
            style="display: flex; justify-content: space-between; gap: 10px; padding: 7px 0; border-bottom: 1px solid var(--border)"
          >
            <span>{{ report.mode || 'demo' }} · {{ report.created_at || '' }}</span>
            <button type="button" class="secondary" style="padding: 3px 9px; font-size: 12px" @click="openReport(report)">查看</button>
          </div>
          <div v-if="!reports.length">暂无报告</div>
        </div>
      </div>
    </div>
  </div>
</template>
