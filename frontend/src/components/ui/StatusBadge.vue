<script setup>
import { computed } from 'vue'
import { statusTone } from '@/utils/format'

const props = defineProps({
  status: { type: String, default: 'unknown' },
  text: { type: String, default: '' }
})

const tone = computed(() => statusTone(props.status))
</script>

<template>
  <span class="badge" :class="tone">{{ text || status }}</span>
</template>
