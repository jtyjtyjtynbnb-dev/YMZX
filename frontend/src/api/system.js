import { get, post } from './http'

export const systemApi = {
  health: () => get('/health'),
  meta: () => get('/api/meta'),
  routes: () => get('/api/routes'),
  diagnostics: () => get('/api/diagnostics'),
  seedDemo: () => post('/api/demo/seed')
}
