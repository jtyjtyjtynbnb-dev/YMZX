import { get, post } from './http'

export const mapApi = {
  config: () => get('/api/map/config'),
  sites: () => get('/api/map/sites'),
  series: (id) => get(`/api/map/sites/${encodeURIComponent(id)}/series`),
  evacuation: (id) => get(`/api/map/sites/${encodeURIComponent(id)}/evacuation`),
  analyze: (payload) => post('/analyze/sensors', payload)
}
