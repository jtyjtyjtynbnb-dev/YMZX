import { get, post, put } from './http'

export const aiApi = {
  config: () => get('/api/ai/config'),
  providers: () => get('/api/ai/providers'),
  save: (payload) => put('/api/ai/config', payload),
  test: (profile) => post('/api/ai/config/test', { profile })
}
