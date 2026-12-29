<script setup>
import { computed } from 'vue'
import { useMonitoringStore } from '@/stores/monitoring'
import { useToastStore } from '@/stores/toast'
import { lineOptions } from '@/utils/charts'
import { levelTone, trendLabels, trendSeries } from '@/utils/format'
import PageHeader from '@/components/ui/PageHeader.vue'
import KpiCard from '@/components/ui/KpiCard.vue'
import BaseChart from '@/components/ui/BaseChart.vue'

const store = useMonitoringStore()
const toast = useToastStore()

const kpis = computed(() => {
  const s = store.summary
  return [
    { label: '监测站点', value: s.sites || 0 },
    { label: '运行设备', value: s.running || 0 },
    { label: '待确认报警', value: s.unacknowledged || 0, tone: s.unacknowledged ? 'danger' : '' },
    { label: '总流量 m³/h', value: s.total_flow || 0 }
  ]
})

const flow = computed(() => {
  const sites = store.sites
  const wells = sites.filter((s) => s.type.includes('井'))
  const stations = sites.filter((s) => s.type.includes('站'))
  const boilers = sites.filter((s) => s.type.includes('锅炉'))
  const separation = sites.filter((s) => s.type === '联合站')
  return [
    { name: '单井 / 水源井', count: wells.length },
    { name: '集输站', count: stations.length },
    { name: '锅炉 / 联合站', count: boilers.length + separation.length },
    { name: '外输 / 计量', count: sites.length }
  ]
})

const alarms = computed(() => store.alarms.slice(0, 6))

const total = computed(() => store.summary.total_flow || 100)
const trend = computed(() => ({
  data: {
    labels: trendLabels(24),
    datasets: [
      { label: '产液', data: trendSeries(total.value * 0.42, 1), borderColor: '#3fc1d4', borderWidth: 2, pointRadius: 0, tension: 0.35 },
      { label: '外输', data: trendSeries(total.value * 0.33, 4), borderColor: '#3ddc97', borderWidth: 2, pointRadius: 0, tension: 0.35 },
      { label: '注水', data: trendSeries(total.value * 0.25, 7), borderColor: '#f0b64b', borderWidth: 2, pointRadius: 0, tension: 0.35 }
    ]
  },
  options: lineOptions('m³/h')
}))

async function ack(alarm) {
  try {
    await store.ackAlarm(alarm.id)
    toast.push('报警已确认')
  } catch (err) {
    toast.error(`确认失败：${err.message}`)
  }
}
</script>

<template>
  <div>
    <PageHeader title="全域总览" description="设备状态、工艺流程与实时报警；报警确认会写回后端。">
      <template #actions>
        <RouterLink class="btn secondary" to="/process/statistics">查看统计</RouterLink>
      </template>
    </PageHeader>

    <div class="kpi-grid">
      <KpiCard v-for="k in kpis" :key="k.label" :label="k.label" :value="k.value" :tone="k.tone || ''" />
    </div>

    <div class="panel">
      <h2>工艺流程</h2>
      <div class="flow">
        <template v-for="(node, index) in flow" :key="node.name">
          <div class="flow-node">
            <div class="n">{{ node.name }}</div>
            <div class="s">{{ node.count }} 个点位</div>
          </div>
          <span v-if="index < flow.length - 1" class="flow-arrow">→</span>
        </template>
      </div>
    </div>

    <div class="panel">
      <h2>生产趋势（演示）</h2>
      <BaseChart type="line" :data="trend.data" :options="trend.options" :height="240" />
    </div>

    <div class="panel">
      <h2>实时报警</h2>
      <div v-if="alarms.length" class="alarm-list">
        <div v-for="alarm in alarms" :key="alarm.id" class="alarm-item" :class="{ ack: alarm.acknowledged }">
          <span class="badge" :class="levelTone(alarm.level)">{{ alarm.level }}级</span>
          <div class="meta">
            <div class="msg">{{ alarm.message }}</div>
            <div class="sub">{{ alarm.site }} · {{ alarm.time }}<span v-if="alarm.acknowledged"> · 已确认</span></div>
          </div>
          <button v-if="!alarm.acknowledged" type="button" class="secondary" @click="ack(alarm)">确认</button>
        </div>
      </div>
      <div v-else class="empty">当前没有报警</div>
    </div>
  </div>
</template>
