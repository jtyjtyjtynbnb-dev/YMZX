import { defineStore } from 'pinia'
import { monitoringApi } from '@/api/monitoring'

export const useMonitoringStore = defineStore('monitoring', {
  state: () => ({
    sites: [],
    alarms: [],
    summary: {},
    loading: false,
    error: '',
    updatedAt: null
  }),
  actions: {
    applyState(state = {}) {
      this.sites = state.sites || []
      this.alarms = state.alarms || []
      this.summary = state.summary || {}
      this.updatedAt = new Date()
    },
    async load() {
      this.loading = true
      this.error = ''
      try {
        this.applyState(await monitoringApi.state())
      } catch (err) {
        this.error = err.message
      } finally {
        this.loading = false
      }
    },
    async run(action, ...args) {
      const data = await action(...args)
      if (data && data.state) this.applyState(data.state)
      return data
    },
    upsertSite(site) {
      return this.run(monitoringApi.upsertSite, site)
    },
    setStatus(id, status) {
      return this.run(monitoringApi.setStatus, id, status)
    },
    enableAll() {
      return this.run(monitoringApi.enableAll)
    },
    ackAlarm(id) {
      return this.run(monitoringApi.ackAlarm, id)
    },
    removeSite(id) {
      return this.run(monitoringApi.removeSite, id)
    },
    importConfig(json) {
      return this.run(monitoringApi.importConfig, json)
    }
  }
})
