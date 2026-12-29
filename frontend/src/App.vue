<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import AppHeader from '@/components/layout/AppHeader.vue'
import AiConfigModal from '@/components/ui/AiConfigModal.vue'
import ToastHost from '@/components/ui/ToastHost.vue'

const route = useRoute()
const isFull = computed(() => route.meta.full === true)
</script>

<template>
  <AppHeader />
  <main class="shell" :class="{ full: isFull }">
    <RouterView />
  </main>
  <AiConfigModal />
  <ToastHost />
</template>
