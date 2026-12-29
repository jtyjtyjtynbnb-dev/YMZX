<script setup>
import { computed, onMounted, ref } from 'vue'
import { dashboardApi } from '@/api/dashboard'
import { usePolling } from '@/composables/usePolling'
import { useToastStore } from '@/stores/toast'
import { barOptions, lineOptions } from '@/utils/charts'
import { severityClass } from '@/utils/format'
import PageHeader from '@/components/ui/PageHeader.vue'
import KpiCard from '@/components/ui/KpiCard.vue'
import BaseChart from '@/components/ui/BaseChart.vue'

const summary = ref(null)
const error = ref('')
const loading = ref(true)
const llm = ref({ busy: false, status: '', result: null })
const seeding = ref('')
const seedStatus = ref('')
const toast = useToastStore()

async function load() {
  try {
    summary.value = await dashboardApi.summary()
    error.value = ''
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}

usePolling(load, 30000)

onMounted(() => window.addEventListener('demo-seeded', load))

const kpis = computed(() => {
  const d = summary.value || {}
  return [
    { label: '配置站点', value: d.configured_sites_count },
    { label: '传感器读数', value: d.sensor_readings_total },
    { label: '有数据区域', value: d.distinct_regions_with_data },
    { label: '告警总数', value: d.alerts_total },
    { label: '近 24h 告警', value: d.alerts_last_24h, tone: d.alerts_last_24h > 0 ? 'warn' : '' },
    { label: '近 24h 严重', value: d.critical_alerts_last_24h, tone: d.critical_alerts_last_24h > 0 ? 'danger' : '' },
    { label: '近 24h 高', value: d.high_alerts_last_24h },
    { label: '分析报告', value: d.analysis_reports_total },
    { label: '体征记录', value: d.worker_vitals_total },
    { label: '近 24h 读数', value: d.sensor_readings_last_24h },
    { label: '近 24h 异常体征', value: d.worker_vitals_abnormal_last_24h },
    { label: '近 24h 新报告', value: d.analysis_reports_last_24h }
  ]
})

const alerts = computed(() => (summary.value?.recent_alerts || []).slice(0, 8))

const severityChart = computed(() => {
  const sev = summary.value?.alerts_by_severity_24h || {}
  const keys = Object.keys(sev)
  return {
    type: 'bar',
    data: {
      labels: keys,
      datasets: [
        {
          data: keys.map((k) => sev[k]),
          backgroundColor: keys.map((k) => {
            const s = k.toLowerCase()
            if (s === 'critical') return '#f26d6d'
            if (s === 'high') return '#ff9a76'
            if (s === 'medium' || s === 'warning') return '#f0b64b'
            return '#3fc1d4'
          }),
          borderRadius: 6,
          maxBarThickness: 42
        }
      ]
    },
    options: barOptions('条')
  }
})

const hourChart = computed(() => {
  const rows = summary.value?.readings_by_hour_smoothed || []
  return {
    type: 'line',
    data: {
      labels: rows.map((r) => r.label),
      datasets: [
        {
          label: '读数',
          data: rows.map((r) => r.count),
          borderColor: '#3fc1d4',
          backgroundColor: 'rgba(63,193,212,.14)',
          fill: true,
          borderWidth: 2,
          pointRadius: 0,
          tension: 0.35
        }
      ]
    },
    options: lineOptions('条')
  }
})

const regionChart = computed(() => {
  const rows = summary.value?.top_regions_24h || []
  return {
    type: 'bar',
    data: {
      labels: rows.map((r) => r.region),
      datasets: [
        { data: rows.map((r) => r.count), backgroundColor: 'rgba(63,193,212,.55)', borderRadius: 5, maxBarThickness: 18 }
      ]
    },
    options: barOptions('条', true)
  }
})

async function runOverview(mode) {
  llm.value.busy = true
  llm.value.status = mode === 'demo' ? '正在生成规则摘要…' : '正在请求大模型…'
  try {
    const res = await dashboardApi.overview(mode)
    llm.value.result = res.result || null
    llm.value.status = `已完成 · ${res.profile || res.provider_label || res.provider || llm.value.result?.source || 'rules'}`
  } catch (err) {
    llm.value.status = ''
    toast.error(`总体评估失败：${err.message}`)
  } finally {
    llm.value.busy = false
  }
}

const SEED_ACTIONS = [
  { kind: 'base', label: '一键写入演示数据', url: '/api/demo/seed' },
  { kind: 'mine', label: '载入全站多时序', url: '/api/demo/seed_mine_oilfield' },
  { kind: 'dense', label: '加厚全站演示', url: '/api/demo/seed_mine_oilfield?dense=1' },
  { kind: 'csv', label: '载入演示 CSV', url: '/api/demo/load_bundled_csv?file=demo_na_ported_china.csv' }
]

async function seedDemo(action) {
  seeding.value = action.kind
  seedStatus.value = '正在写入…'
  try {
    const res = await fetch(action.url, { method: 'POST', headers: { Accept: 'application/json' } })
    const data = await res.json()
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`)
    const parts = []
    if (data.sensor_rows_inserted != null) parts.push(`传感器 ${data.sensor_rows_inserted} 条`)
    if (data.inserted != null) parts.push(`入库 ${data.inserted} 条`)
    if (data.rule_alerts_inserted != null) parts.push(`告警 ${data.rule_alerts_inserted} 条`)
    if (data.worker_vitals_inserted != null) parts.push(`体征 ${data.worker_vitals_inserted} 条`)
    seedStatus.value = `已写入：${parts.join('，')}`
    toast.push('演示数据已写入')
    load()
  } catch (err) {
    seedStatus.value = `失败：${err.message}`
    toast.error(`写入失败：${err.message}`)
  } finally {
    seeding.value = ''
  }
}

function toneClass(result) {
  const s = result?.overall_status
  return s === 'critical' ? 'critical' : s === 'attention' ? 'attention' : 'normal'
}
</script>

<template>
  <div>
    <PageHeader title="运行总览" description="传感器、告警、体征与报告的聚合视图；近 24 小时窗口与接口口径一致。">
      <template #actions>
        <button type="button" class="secondary" @click="load">刷新</button>
      </template>
    </PageHeader>

    <div v-if="error" class="panel"><p class="muted">加载失败：{{ error }}</p></div>

    <template v-else>
      <div class="kpi-grid">
        <KpiCard v-for="k in kpis" :key="k.label" :label="k.label" :value="k.value ?? '—'" :tone="k.tone || ''" />
      </div>

      <div class="overview-grid">
        <div class="stack">
          <div class="chart-card">
            <h3>近 24h · 传感器读数（按小时）</h3>
            <BaseChart v-if="hourChart.data.labels.length" type="line" :data="hourChart.data" :options="hourChart.options" />
            <div v-else class="empty">暂无近 24h 数据</div>
          </div>
          <div class="chart-card">
            <h3>近 24h · 读数 Top 区域</h3>
            <BaseChart v-if="regionChart.data.labels.length" type="bar" :data="regionChart.data" :options="regionChart.options" />
            <div v-else class="empty">暂无区域数据</div>
          </div>
        </div>

        <div class="stack">
          <div class="chart-card">
            <h3>近 24h · 告警按严重度</h3>
            <BaseChart v-if="severityChart.data.labels.length" type="bar" :data="severityChart.data" :options="severityChart.options" />
            <div v-else class="empty">近 24h 暂无告警</div>
          </div>

          <div class="card">
            <h2>总体分析评估</h2>
            <p class="hint">优先调用 AI 配置中启用的大模型（失败自动回退）；全部不可用时回落本地规则摘要。</p>
            <div class="overview-actions">
              <button type="button" class="primary" :disabled="llm.busy" @click="runOverview('auto')">大模型总体评估</button>
              <button type="button" class="secondary" :disabled="llm.busy" @click="runOverview('demo')">规则快速摘要</button>
            </div>
            <p class="hint">{{ llm.status }}</p>

            <div v-if="llm.result" class="assess" style="margin-top: 10px">
              <span class="badge" :class="toneClass(llm.result)">{{ llm.result.overall_status }}</span>
              <p>{{ llm.result.summary_zh || '—' }}</p>
              <template v-if="llm.result.key_risks?.length">
                <h3 class="hint">关键风险</h3>
                <ul>
                  <li v-for="(risk, i) in llm.result.key_risks" :key="i">{{ risk }}</li>
                </ul>
              </template>
              <template v-if="llm.result.recommendations?.length">
                <h3 class="hint">处置建议</h3>
                <ul>
                  <li v-for="(rec, i) in llm.result.recommendations" :key="i">{{ rec }}</li>
                </ul>
              </template>
            </div>
          </div>
        </div>
      </div>

      <div class="panel">
        <h2>近期告警流水</h2>
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>时间</th><th>严重度</th><th>参数</th><th>值</th><th>建议 / 说明</th></tr>
            </thead>
            <tbody>
              <tr v-for="a in alerts" :key="a.id">
                <td class="mono">{{ a.created_at || '—' }}</td>
                <td :class="severityClass(a.severity)">{{ a.severity || '—' }}</td>
                <td>{{ a.parameter || '—' }}</td>
                <td class="mono">{{ a.value ?? '—' }}</td>
                <td>{{ a.recommendation || '—' }}</td>
              </tr>
              <tr v-if="!alerts.length"><td colspan="5" class="empty">近 24h 暂无告警</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <h2>演示数据</h2>
        <p class="hint">首次启动若库为空会自动灌数；也可手动补数，重复写入会叠加。</p>
        <div class="overview-actions">
          <button
            v-for="action in SEED_ACTIONS"
            :key="action.kind"
            type="button"
            class="secondary"
            :disabled="!!seeding"
            @click="seedDemo(action)"
          >
            {{ seeding === action.kind ? '写入中…' : action.label }}
          </button>
        </div>
        <p class="hint">{{ seedStatus }}</p>
      </div>

      <p class="hint">
        导出：
        <a href="/api/export/alerts.csv?limit=5000">告警 CSV</a> ·
        <a href="/api/export/sensor_readings.csv?limit=5000">读数 CSV</a> ·
        <a href="/api/export/analysis_reports.csv?limit=2000">报告 CSV</a>
      </p>
    </template>
  </div>
</template>
