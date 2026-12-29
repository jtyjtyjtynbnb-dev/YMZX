<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Chart } from 'chart.js'

const props = defineProps({
  type: { type: String, default: 'line' },
  data: { type: Object, required: true },
  options: { type: Object, default: () => ({}) },
  height: { type: [Number, String], default: 220 }
})

const canvas = ref(null)
let chart = null

function render() {
  if (!canvas.value) return
  if (chart) {
    chart.destroy()
    chart = null
  }
  chart = new Chart(canvas.value.getContext('2d'), {
    type: props.type,
    data: props.data,
    options: props.options
  })
}

onMounted(render)
watch(() => [props.type, props.data, props.options], render, { deep: true })
onBeforeUnmount(() => {
  if (chart) {
    chart.destroy()
    chart = null
  }
})
</script>

<template>
  <div :style="{ height: typeof height === 'number' ? `${height}px` : height }">
    <canvas ref="canvas"></canvas>
  </div>
</template>
