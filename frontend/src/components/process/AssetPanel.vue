<script setup>
import { computed, ref } from 'vue'
import { useMonitoringStore } from '@/stores/monitoring'
import { useToastStore } from '@/stores/toast'
import { matchSites } from '@/domain/processViews'
import { lineOptions } from '@/utils/charts'
import { fmt, trendLabels, trendSeries } from '@/utils/format'
import PageHeader from '@/components/ui/PageHeader.vue'
import KpiCard from '@/components/ui/KpiCard.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import BaseChart from '@/components/ui/BaseChart.vue'
import SiteFormModal from '@/components/process/SiteFormModal.vue'

const props = defineProps({
  viewId: { type: String, required: true },
  title: { type: String, required: true }
})

const store = useMonitoringStore()
const toast = useToastStore()
const editing = ref(null)
const modalOpen = ref(false)

const sites = computed(() => matchSites(props.viewId, store.sites))
const running = computed(() => sites.value.filter((s) => s.status === '运行').length)
const maintenance = computed(() => sites.value.filter((s) => s.status === '检修').length)
const avgPressure = computed(() => {
  if (!sites.value.length) return 0
  return sites.value.reduce((sum, s) => sum + (Number(s.pressure) || 0), 0) / sites.value.length
})

const trend = computed(() => {
  const totalFlow = sites.value.reduce((sum, s) => sum + (Number(s.flow) || 0), 0) || 50
  return {
    data: {
      labels: trendLabels(24),
      datasets: [
        { label: '压力 MPa', data: trendSeries(avgPressure.value || 1, 2), borderColor: '#3fc1d4', borderWidth: 2, pointRadius: 0, tension: 0.35 },
        { label: '流量 m³/h', data: trendSeries(totalFlow, 5), borderColor: '#3ddc97', borderWidth: 2, pointRadius: 0, tension: 0.35 }
      ]
    },
    options: lineOptions()
  }
})

function edit(site) {
  editing.value = site
  modalOpen.value = true
}

async function toggle(site) {
  const next = site.status === '运行' ? '检修' : '运行'
  try {
    await store.setStatus(site.id, next)
    toast.push(`${site.name} → ${next}`)
  } catch (err) {
    toast.error(`切换失败：${err.message}`)
  }
}

function onSaved() {
  modalOpen.value = false
}
</script>

<template>
  <div>
    <PageHeader :title="title" description="按设备类型筛选的工艺参数；编辑与状态切换会写回后端。" />

    <div class="kpi-grid">
      <KpiCard label="设备数量" :value="sites.length" />
      <KpiCard label="运行中" :value="running" />
      <KpiCard label="检修中" :value="maintenance" :tone="maintenance ? 'warn' : ''" />
      <KpiCard label="平均压力 MPa" :value="avgPressure.toFixed(2)" />
    </div>

    <div v-if="sites.length" class="asset-grid">
      <article v-for="site in sites" :key="site.id" class="asset-card">
        <div class="top">
          <div>
            <div class="name">{{ site.name }}</div>
            <div class="id">{{ site.id }}</div>
          </div>
          <StatusBadge :status="site.status" />
        </div>
        <div class="asset-metrics">
          <div class="metric"><div class="k">压力</div><div class="v">{{ fmt(site.pressure, 'MPa') }}</div></div>
          <div class="metric"><div class="k">流量</div><div class="v">{{ fmt(site.flow, 'm³/h') }}</div></div>
          <div class="metric"><div class="k">温度</div><div class="v">{{ fmt(site.temperature, '°C') }}</div></div>
          <div class="metric"><div class="k">类型</div><div class="v">{{ site.type }}</div></div>
        </div>
        <div class="foot">
          <button type="button" @click="edit(site)">编辑参数</button>
          <button type="button" class="secondary" @click="toggle(site)">切换状态</button>
        </div>
      </article>
    </div>
    <div v-else class="empty">该类型下暂无点位</div>

    <div class="panel" style="margin-top: 16px">
      <h2>实时工艺参数</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>编号</th><th>名称</th><th>类型</th><th>状态</th><th>压力 MPa</th><th>流量 m³/h</th><th>温度 °C</th></tr>
          </thead>
          <tbody>
            <tr v-for="site in sites" :key="site.id">
              <td class="mono">{{ site.id }}</td>
              <td>{{ site.name }}</td>
              <td>{{ site.type }}</td>
              <td><StatusBadge :status="site.status" /></td>
              <td class="mono">{{ fmt(site.pressure) }}</td>
              <td class="mono">{{ fmt(site.flow) }}</td>
              <td class="mono">{{ fmt(site.temperature) }}</td>
            </tr>
            <tr v-if="!sites.length"><td colspan="7" class="empty">暂无点位</td></tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="panel">
      <h2>压力 / 流量趋势（演示）</h2>
      <BaseChart type="line" :data="trend.data" :options="trend.options" :height="220" />
    </div>

    <SiteFormModal v-model="modalOpen" :site="editing" @saved="onSaved" />
  </div>
</template>
