<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { mapApi } from '@/api/map'
import { useToastStore } from '@/stores/toast'
import { wgs84ToGcj02 } from '@/utils/geo'
import { lineOptions } from '@/utils/charts'
import BaseModal from '@/components/ui/BaseModal.vue'
import BaseChart from '@/components/ui/BaseChart.vue'

const toast = useToastStore()
const mapEl = ref(null)
const siteList = ref([])
const loading = ref(true)
const loadError = ref('')
const modalOpen = ref(false)
const selected = ref(null)
const detail = ref({ series: null, output: '', busy: false })

let map = null
let markers = []

const seriesChart = computed(() => {
  const series = detail.value.series
  if (!series) return null
  return {
    data: {
      labels: series.labels || [],
      datasets: [
        { label: '甲烷 ppm', data: series.series?.methane_ppm || [], borderColor: '#3fc1d4', borderWidth: 2, pointRadius: 0, tension: 0.3, yAxisID: 'y' },
        { label: 'H₂S ppm', data: series.series?.hydrogen_sulfide_ppm || [], borderColor: '#f26d6d', borderWidth: 2, pointRadius: 0, tension: 0.3, yAxisID: 'y' },
        { label: '温度 °C', data: series.series?.temperature_c || [], borderColor: '#3ddc97', borderWidth: 1.5, pointRadius: 0, tension: 0.3, yAxisID: 'y1' }
      ]
    },
    options: {
      ...lineOptions(),
      scales: {
        x: { grid: { color: 'rgba(30,50,68,.5)' }, ticks: { color: '#5f7688', maxTicksLimit: 6, font: { size: 10 } } },
        y: { position: 'left', grid: { color: 'rgba(30,50,68,.5)' }, ticks: { color: '#5f7688', font: { size: 10 } }, title: { display: true, text: 'ppm', color: '#5f7688', font: { size: 10 } } },
        y1: { position: 'right', grid: { drawOnChartArea: false }, ticks: { color: '#5f7688', font: { size: 10 } }, title: { display: true, text: '°C', color: '#5f7688', font: { size: 10 } } }
      }
    }
  }
})

function severityColor(severity) {
  if (severity === 'critical') return '#f26d6d'
  if (severity === 'warning') return '#f0b64b'
  if (severity === 'ok') return '#3ddc97'
  return '#5f7688'
}

async function initMap() {
  loading.value = true
  try {
    const [cfg, data] = await Promise.all([mapApi.config(), mapApi.sites()])
    siteList.value = data.sites || []
    const useAmap = (cfg.base_layer || 'amap') !== 'osm'
    await nextTick()
    map = L.map(mapEl.value, {
      minZoom: 3,
      maxZoom: useAmap ? 18 : 12,
      zoomControl: false,
      maxBounds: [[15, 70], [56, 140]]
    }).setView([36.5, 104.0], 4)
    L.control.zoom({ position: 'topright' }).addTo(map)
    if (useAmap) {
      L.tileLayer('https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}', {
        subdomains: ['1', '2', '3', '4'],
        attribution: '© 高德软件'
      }).addTo(map)
    } else {
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        subdomains: 'abc',
        attribution: '© OpenStreetMap'
      }).addTo(map)
    }
    markers = siteList.value.map((site) => {
      const [lat, lng] = useAmap
        ? wgs84ToGcj02(Number(site.lat), Number(site.lon))
        : [Number(site.lat), Number(site.lon)]
      const marker = L.circleMarker([lat, lng], {
        radius: 6,
        color: '#07121a',
        weight: 1.5,
        fillColor: severityColor(site.severity),
        fillOpacity: 0.95
      }).addTo(map)
      marker.bindTooltip(`${site.name} · ${site.severity || 'unknown'}`, { direction: 'top', offset: [0, -6] })
      marker.on('click', () => openSite(site))
      return { site, marker, latlng: [lat, lng] }
    })
  } catch (err) {
    loadError.value = err.message
  } finally {
    loading.value = false
  }
}

function focusSite(site) {
  const entry = markers.find((m) => m.site.id === site.id)
  if (map && entry) map.flyTo(entry.latlng, 9, { duration: 0.8 })
  openSite(site)
}

async function openSite(site) {
  selected.value = site
  detail.value = { series: null, output: '', busy: false }
  modalOpen.value = true
  try {
    detail.value.series = await mapApi.series(site.id)
  } catch (err) {
    detail.value.output = `时序加载失败：${err.message}`
  }
}

async function analyze(mode) {
  if (!selected.value) return
  detail.value.busy = true
  detail.value.output = mode === 'demo' ? '正在生成规则分析…' : '正在请求大模型…'
  try {
    const res = await mapApi.analyze({
      mode,
      rows: detail.value.series?.rows_for_analyze || [],
      terrain: selected.value.terrain_hint || ''
    })
    detail.value.output = res.text_report || JSON.stringify(res, null, 2)
  } catch (err) {
    detail.value.output = `分析失败：${err.message}`
    toast.error('分析失败：' + err.message)
  } finally {
    detail.value.busy = false
  }
}

onMounted(initMap)
onBeforeUnmount(() => {
  if (map) {
    map.remove()
    map = null
  }
})
</script>

<template>
  <div class="map-shell">
    <div class="map-rail">
      <div class="rail-title">站点快选（{{ siteList.length }}）</div>
      <button
        v-for="site in siteList"
        :key="site.id"
        type="button"
        :class="`sev-${site.severity || 'unknown'}`"
        @click="focusSite(site)"
      >
        <span class="nm">{{ site.name }}</span>
        <span class="sub">{{ site.region }} · {{ site.severity }} · {{ site.reading_count }} 条</span>
      </button>
      <div v-if="loading" class="empty">加载中…</div>
      <div v-if="loadError" class="empty">加载失败：{{ loadError }}</div>
    </div>
    <div class="map-hint">拖动平移 · 滚轮缩放 · 点击站点查看详情</div>
    <div id="map" ref="mapEl"></div>

    <BaseModal
      v-model="modalOpen"
      :title="selected?.name || ''"
      :meta="selected ? `${selected.region} · 严重度 ${selected.severity} · 读数 ${selected.reading_count}` : ''"
    >
      <div v-if="selected?.hazards?.length" class="alarm-list">
        <div v-for="(hazard, i) in selected.hazards.slice(0, 6)" :key="i" class="alarm-item">
          <span class="badge" :class="hazard.severity === 'critical' ? 'critical' : hazard.severity === 'high' ? 'attention' : 'unknown'">
            {{ hazard.severity }}
          </span>
          <div class="meta">
            <div class="msg">{{ hazard.description }}</div>
            <div class="sub">{{ hazard.location }}</div>
          </div>
        </div>
      </div>
      <div v-else class="empty">该站点暂未触发规则</div>

      <div v-if="seriesChart" style="margin-top: 14px">
        <BaseChart type="line" :data="seriesChart.data" :options="seriesChart.options" :height="250" />
      </div>
      <pre v-if="detail.output" class="report-out" style="margin-top: 12px">{{ detail.output }}</pre>

      <template #actions>
        <button type="button" class="secondary" :disabled="detail.busy" @click="analyze('demo')">演示分析</button>
        <button type="button" class="primary" :disabled="detail.busy" @click="analyze('llm')">深度分析（大模型）</button>
        <button type="button" class="secondary" @click="modalOpen = false">关闭</button>
      </template>
    </BaseModal>
  </div>
</template>
