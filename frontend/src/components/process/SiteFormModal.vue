<script setup>
import { reactive, ref, watch } from 'vue'
import { useMonitoringStore } from '@/stores/monitoring'
import { useToastStore } from '@/stores/toast'
import { SITE_STATUSES, SITE_TYPES } from '@/domain/processViews'
import BaseModal from '@/components/ui/BaseModal.vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  site: { type: Object, default: null }
})
const emit = defineEmits(['update:modelValue', 'saved'])

const store = useMonitoringStore()
const toast = useToastStore()
const saving = ref(false)
const form = reactive({ name: '', type: '计量点', status: '运行', pressure: 0, flow: 0, temperature: 0 })

watch(
  () => [props.modelValue, props.site],
  () => {
    if (!props.modelValue) return
    const site = props.site || {}
    form.name = site.name || ''
    form.type = site.type || '计量点'
    form.status = site.status || '运行'
    form.pressure = site.pressure ?? 0
    form.flow = site.flow ?? 0
    form.temperature = site.temperature ?? 0
  },
  { immediate: true }
)

async function save() {
  if (!form.name.trim()) {
    toast.error('点位名称不能为空')
    return
  }
  saving.value = true
  try {
    await store.upsertSite({ id: props.site?.id, ...form })
    toast.push(props.site ? '已保存点位参数' : '已新增点位')
    emit('update:modelValue', false)
    emit('saved')
  } catch (err) {
    toast.error(`保存失败：${err.message}`)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <BaseModal
    :model-value="modelValue"
    :title="site ? '编辑点位' : '新增计量点'"
    :meta="site ? `编号 ${site.id}` : '新点位默认状态为运行'"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="form-grid">
      <div class="full">
        <label for="f-name">点位名称</label>
        <input id="f-name" v-model="form.name" type="text" />
      </div>
      <div>
        <label for="f-type">类型</label>
        <select id="f-type" v-model="form.type">
          <option v-for="type in SITE_TYPES" :key="type">{{ type }}</option>
        </select>
      </div>
      <div>
        <label for="f-status">状态</label>
        <select id="f-status" v-model="form.status">
          <option v-for="status in SITE_STATUSES" :key="status">{{ status }}</option>
        </select>
      </div>
      <div>
        <label for="f-pressure">压力 MPa</label>
        <input id="f-pressure" v-model.number="form.pressure" type="number" step="0.01" min="0" />
      </div>
      <div>
        <label for="f-flow">流量 m³/h</label>
        <input id="f-flow" v-model.number="form.flow" type="number" step="0.01" min="0" />
      </div>
      <div>
        <label for="f-temp">温度 °C</label>
        <input id="f-temp" v-model.number="form.temperature" type="number" step="0.1" />
      </div>
    </div>
    <template #actions>
      <button type="button" class="primary" :disabled="saving" @click="save">保存</button>
      <button type="button" class="secondary" @click="emit('update:modelValue', false)">取消</button>
    </template>
  </BaseModal>
</template>
