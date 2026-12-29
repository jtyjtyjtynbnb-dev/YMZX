<script setup>
import { computed, ref } from 'vue'
import { useMonitoringStore } from '@/stores/monitoring'
import { useToastStore } from '@/stores/toast'
import { SITE_STATUSES, SITE_TYPES } from '@/domain/processViews'
import { fmt } from '@/utils/format'
import PageHeader from '@/components/ui/PageHeader.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import SiteFormModal from '@/components/process/SiteFormModal.vue'

const store = useMonitoringStore()
const toast = useToastStore()

const filters = ref({ type: '全部类型', status: '全部状态' })
const showForm = ref(false)
const editing = ref(null)
const showImport = ref(false)
const importText = ref('')
const importing = ref(false)

const rows = computed(() =>
  store.sites.filter(
    (s) =>
      (filters.value.type === '全部类型' || s.type === filters.value.type) &&
      (filters.value.status === '全部状态' || s.status === filters.value.status)
  )
)

function openNew() {
  editing.value = null
  showForm.value = true
}
function openEdit(site) {
  editing.value = site
  showForm.value = true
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
async function enableAll() {
  try {
    const res = await store.enableAll()
    toast.push(`已启用 ${res.enabled} 个点位`)
  } catch (err) {
    toast.error(`批量启用失败：${err.message}`)
  }
}
async function doImport() {
  importing.value = true
  try {
    const res = await store.importConfig(importText.value)
    showImport.value = false
    toast.push(`已导入 ${res.imported} 个点位`)
  } catch (err) {
    toast.error(`导入失败：${err.message}`)
  } finally {
    importing.value = false
  }
}
</script>

<template>
  <div>
    <PageHeader title="计量配置" description="点位增删改、采集状态切换与配置导入导出；改动立即写入 monitoring.json。">
      <template #actions>
        <button type="button" class="primary" @click="openNew">新增计量点</button>
      </template>
    </PageHeader>

    <div class="toolbar">
      <select v-model="filters.type">
        <option v-for="type in ['全部类型', ...SITE_TYPES]" :key="type">{{ type }}</option>
      </select>
      <select v-model="filters.status">
        <option v-for="status in ['全部状态', ...SITE_STATUSES]" :key="status">{{ status }}</option>
      </select>
      <span class="spacer"></span>
      <button type="button" class="secondary" @click="enableAll">批量启用</button>
      <button type="button" class="secondary" @click="showImport = true">导入配置</button>
      <a class="btn secondary" :href="'/api/monitoring/export'">导出配置</a>
    </div>

    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>编号</th><th>名称</th><th>类型</th><th>状态</th><th>压力 MPa</th><th>流量 m³/h</th><th>温度 °C</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="site in rows" :key="site.id">
            <td class="mono">{{ site.id }}</td>
            <td>{{ site.name }}</td>
            <td>{{ site.type }}</td>
            <td><StatusBadge :status="site.status" /></td>
            <td class="mono">{{ fmt(site.pressure) }}</td>
            <td class="mono">{{ fmt(site.flow) }}</td>
            <td class="mono">{{ fmt(site.temperature) }}</td>
            <td>
              <div class="row-actions">
                <button type="button" @click="openEdit(site)">编辑</button>
                <button type="button" class="secondary" @click="toggle(site)">切换状态</button>
              </div>
            </td>
          </tr>
          <tr v-if="!rows.length"><td colspan="8" class="empty">没有匹配的点位</td></tr>
        </tbody>
      </table>
    </div>

    <SiteFormModal v-model="showForm" :site="editing" @saved="showForm = false" />

    <BaseModal v-model="showImport" title="导入计量配置" meta="导入会整体替换当前 sites / alarms">
      <textarea v-model="importText" placeholder='{"sites":[...],"alarms":[...]}'></textarea>
      <template #actions>
        <button type="button" class="primary" :disabled="importing" @click="doImport">导入</button>
        <button type="button" class="secondary" @click="showImport = false">取消</button>
      </template>
    </BaseModal>
  </div>
</template>
