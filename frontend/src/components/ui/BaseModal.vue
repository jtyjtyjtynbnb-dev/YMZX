<script setup>
import { onBeforeUnmount, onMounted } from 'vue'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  title: { type: String, default: '' },
  meta: { type: String, default: '' }
})
const emit = defineEmits(['update:modelValue'])

function close() {
  emit('update:modelValue', false)
}
function onKey(event) {
  if (event.key === 'Escape' && props.modelValue) close()
}
onMounted(() => document.addEventListener('keydown', onKey))
onBeforeUnmount(() => document.removeEventListener('keydown', onKey))
</script>

<template>
  <Teleport to="body">
    <div v-if="modelValue" class="modal-overlay open" @click.self="close">
      <div class="modal">
        <button type="button" class="close-x" aria-label="关闭" @click="close">&times;</button>
        <h2 v-if="title">{{ title }}</h2>
        <p v-if="meta" class="meta">{{ meta }}</p>
        <slot />
        <div v-if="$slots.actions" class="modal-actions">
          <slot name="actions" />
        </div>
      </div>
    </div>
  </Teleport>
</template>
