<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useMonitoringStore } from '@/stores/monitoring'
import { usePolling } from '@/composables/usePolling'
import { PROCESS_VIEWS, findView } from '@/domain/processViews'
import ProcessOverviewPanel from '@/components/process/ProcessOverviewPanel.vue'
import AssetPanel from '@/components/process/AssetPanel.vue'
import StatisticsPanel from '@/components/process/StatisticsPanel.vue'
import MeteringPanel from '@/components/process/MeteringPanel.vue'

const route = useRoute()
const store = useMonitoringStore()

const activeView = computed(() => {
  const id = route.params.view || 'overview'
  return PROCESS_VIEWS.some((v) => v.id === id) ? id : 'overview'
})
const activeLabel = computed(() => findView(activeView.value).label)

store.load()
usePolling(() => store.load(), 20000)
</script>

<template>
  <div class="process-layout">
    <aside class="subnav" aria-label="生产监控视图">
      <div class="group-title">生产监控</div>
      <RouterLink
        v-for="view in PROCESS_VIEWS"
        :key="view.id"
        :to="view.id === 'overview' ? '/process' : `/process/${view.id}`"
        :class="{ active: activeView === view.id }"
      >
        {{ view.label }}
      </RouterLink>
      <RouterLink to="/worker" class="external-link">工人安全 ↗</RouterLink>
    </aside>

    <section>
      <div v-if="store.error" class="panel">
        <p class="muted">监测数据加载失败：{{ store.error }}</p>
        <button type="button" class="secondary" @click="store.load()">重试</button>
      </div>
      <template v-else>
        <ProcessOverviewPanel v-if="activeView === 'overview'" />
        <StatisticsPanel v-else-if="activeView === 'statistics'" />
        <MeteringPanel v-else-if="activeView === 'metering'" />
        <AssetPanel v-else :view-id="activeView" :title="activeLabel" />
      </template>
    </section>
  </div>
</template>
