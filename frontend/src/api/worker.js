import { get, post } from './http'

export const workerApi = {
  readings: (region) => get(`/sensor_readings?limit=1&region=${encodeURIComponent(region)}`),
  vitals: (region) => get(`/api/worker/vitals?limit=5&region=${encodeURIComponent(region)}`),
  alerts: () => get('/alerts?limit=5'),
  seedVitals: () => post('/api/worker/vitals/seed')
}
