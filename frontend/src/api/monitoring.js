import { del, get, post } from './http'

export const monitoringApi = {
  state: () => get('/api/monitoring/state'),
  upsertSite: (site) => post('/api/monitoring/sites', site),
  setStatus: (id, status) => post(`/api/monitoring/sites/${encodeURIComponent(id)}/status`, { status }),
  enableAll: () => post('/api/monitoring/sites/enable_all'),
  ackAlarm: (id) => post(`/api/monitoring/alarms/${encodeURIComponent(id)}/ack`),
  addAlarm: (alarm) => post('/api/monitoring/alarms', alarm),
  removeSite: (id) => del(`/api/monitoring/sites/${encodeURIComponent(id)}`),
  importConfig: (json) => post('/api/monitoring/import', { json }),
  exportUrl: '/api/monitoring/export'
}
