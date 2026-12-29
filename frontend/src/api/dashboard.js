import { get, post } from './http'

export const dashboardApi = {
  summary: () => get('/dashboard/summary'),
  overview: (mode = 'auto') => post('/dashboard/llm_overview', { mode })
}
