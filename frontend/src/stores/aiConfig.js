import { defineStore } from 'pinia'
import { aiApi } from '@/api/ai'

let inflightLoad = null

export const useAiConfigStore = defineStore('aiConfig', {
  state: () => ({
    isOpen: false,
    config: null,
    loading: false,
    saving: false,
    testing: false,
    lastTest: null,
    error: ''
  }),
  getters: {
    effective: (state) => state.config?.effective || null,
    profiles: (state) => state.config?.profiles || [],
    catalog: (state) => state.config?.catalog || []
  },
  actions: {
    openDialog() {
      this.isOpen = true
    },
    closeDialog() {
      this.isOpen = false
      this.error = ''
    },
    async load() {
      if (this.config) return this.config
      if (inflightLoad) return inflightLoad
      this.loading = true
      this.error = ''
      inflightLoad = (async () => {
        try {
          this.config = await aiApi.config()
          return this.config
        } catch (err) {
          this.error = err.message
          throw err
        } finally {
          inflightLoad = null
          this.loading = false
        }
      })()
      return inflightLoad
    },
    async reload() {
      this.config = null
      return this.load()
    },
    async save(payload) {
      this.saving = true
      try {
        const data = await aiApi.save(payload)
        this.config = data.config
        return data
      } finally {
        this.saving = false
      }
    },
    async test(profile) {
      this.testing = true
      this.lastTest = null
      try {
        this.lastTest = await aiApi.test(profile)
        return this.lastTest
      } catch (err) {
        this.lastTest = {
          ok: false,
          error: err.payload?.error || err.message,
          latency_ms: err.payload?.latency_ms
        }
        return this.lastTest
      } finally {
        this.testing = false
      }
    }
  }
})
