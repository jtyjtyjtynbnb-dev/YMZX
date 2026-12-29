import { get, post } from './http'

export const analysisApi = {
  analyze: (payload) => post('/analyze/sensors', payload),
  reports: (limit = 8) => get(`/analysis/reports?limit=${limit}`),
  report: (id) => get(`/analysis/reports/${id}`)
}
