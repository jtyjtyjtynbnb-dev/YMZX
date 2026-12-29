<script setup>
import { computed } from 'vue'
import { useMonitoringStore } from '@/stores/monitoring'
import { donutOptions, lineOptions, PALETTE } from '@/utils/charts'
import { countBy, trendLabels, trendSeries } from '@/utils/format'
import PageHeader from '@/components/ui/PageHeader.vue'
import BaseChart from '@/components/ui/BaseChart.vue'

const store = useMonitoringStore()

function donut(counts) {
  const keys = Object.keys(counts)
  return {
    data: {
      labels: keys,
      datasets: [
        {
          data: keys.map((k) => counts[k]),
          backgroundColor: PALETTE,
          borderColor: '#0e1923',
          borderWidth: 3
        }
      ]
    },
    options: donutOptions()
  }
}

const typeChart = computed(() => donut(countBy(store.sites, (s) => s.type)))
const statusChart = computed(() => donut(countBy(store.sites, (s) => s.status)))
const levelChart = computed(() => donut(countBy(store.alarms, (a) => `${a.level}级`)))
const ackChart = computed(() => donut(countBy(store.alarms, (a) => (a.acknowledged ? '已确认' : '待确认'))))

const total = computed(() => store.summary.total_flow || 100)
const liquidChart = computed(() => ({
  data: {
    labels: trendLabels(24),
    datasets: [
      { label: '产液', data: trendSeries(total.value * 0.5, 3), borderColor: PALETTE[0], borderWidth: 2, pointRadius: 0, tension: 0.35 }
    ]
  },
  options: lineOptions('m³/h')
}))
const outChart = computed(() => ({
  data: {
    labels: trendLabels(24),
    datasets: [
      { label: '外输', data: trendSeries(total.value * 0.34, 8), borderColor: PALETTE[1], borderWidth: 2, pointRadius: 0, tension: 0.35 }
    ]
  },
  options: lineOptions('m³/h')
}))
</script>

<template>
  <div>
    <PageHeader title="生产统计" description="设备类型、运行状态、报警级别与确认情况的分布。" />

    <div class="stat-grid">
      <div class="card donut-card">
        <h3>设备类型分布</h3>
        <BaseChart type="doughnut" :data="typeChart.data" :options="typeChart.options" :height="190" />
      </div>
      <div class="card donut-card">
        <h3>运行状态分布</h3>
        <BaseChart type="doughnut" :data="statusChart.data" :options="statusChart.options" :height="190" />
      </div>
      <div class="card donut-card">
        <h3>报警级别分布</h3>
        <BaseChart type="doughnut" :data="levelChart.data" :options="levelChart.options" :height="190" />
      </div>
      <div class="card donut-card">
        <h3>报警确认情况</h3>
        <BaseChart type="doughnut" :data="ackChart.data" :options="ackChart.options" :height="190" />
      </div>
    </div>

    <div class="charts">
      <div class="chart-card">
        <h3>产液趋势（演示）</h3>
        <BaseChart type="line" :data="liquidChart.data" :options="liquidChart.options" />
      </div>
      <div class="chart-card">
        <h3>外输趋势（演示）</h3>
        <BaseChart type="line" :data="outChart.data" :options="outChart.options" />
      </div>
    </div>
  </div>
</template>
