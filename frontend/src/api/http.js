/** 统一 HTTP 客户端：JSON、错误封装、request-id 透传。 */
export class ApiError extends Error {
  constructor(message, { status = 0, requestId = '', payload = null } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.requestId = requestId
    this.payload = payload
  }
}

export async function request(url, { method = 'GET', body, headers = {} } = {}) {
  const options = { method, headers: { Accept: 'application/json', ...headers } }
  if (body !== undefined) {
    options.headers['Content-Type'] = 'application/json'
    options.body = JSON.stringify(body)
  }
  let res
  try {
    res = await fetch(url, options)
  } catch (err) {
    throw new ApiError('网络不可用：' + err.message)
  }
  const text = await res.text()
  let data = {}
  try {
    data = text ? JSON.parse(text) : {}
  } catch {
    data = { raw: text }
  }
  if (!res.ok) {
    throw new ApiError(data.error || data.message || `HTTP ${res.status}`, {
      status: res.status,
      requestId: res.headers.get('X-Request-ID') || data.request_id || '',
      payload: data
    })
  }
  return data
}

export const get = (url) => request(url)
export const post = (url, body = {}) => request(url, { method: 'POST', body })
export const put = (url, body = {}) => request(url, { method: 'PUT', body })
export const del = (url) => request(url, { method: 'DELETE' })
