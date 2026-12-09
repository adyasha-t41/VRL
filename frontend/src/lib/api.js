// Thin client for the VRL backend (FastAPI). Plain fetch, no dependencies.

export const API_BASE = (
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
).replace(/\/$/, '')

/** Send a request; resolve with parsed JSON, reject with a readable Error. */
async function request(path, { method = 'GET', params, body } = {}) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value != null) query.set(key, String(value))
  }
  const qs = query.toString()
  const options = { method }
  if (body !== undefined) {
    options.headers = { 'Content-Type': 'application/json' }
    options.body = JSON.stringify(body)
  }

  let res
  try {
    res = await fetch(`${API_BASE}${path}${qs ? `?${qs}` : ''}`, options)
  } catch {
    throw new Error(`Can't reach the backend at ${API_BASE}`)
  }
  if (!res.ok) throw new Error(`${method} ${path} failed (${res.status})`)
  return res.json()
}

export const getHubs = () => request('/hubs')
export const getTrucks = (hubId) =>
  request('/trucks', { params: { hub_id: hubId } })
export const getAlerts = (hubId) =>
  request('/alerts', { params: { hub_id: hubId } })
export const getKpis = (hubId) =>
  request('/kpis', { params: { hub_id: hubId } })

export const getMessages = () => request('/messages')
export const getConfig = () => request('/config')
/** Pretend `phone` sent `body` on WhatsApp (mock mode only); resolves { reply }. */
export const sendMockIncoming = (phone, body) =>
  request('/whatsapp/mock/incoming', {
    method: 'POST',
    body: { from_phone: phone, body },
  })

export const getSim = () => request('/sim/status')
export const startSim = (factor) =>
  request('/sim/start', { method: 'POST', body: { factor } })
export const stopSim = () => request('/sim/stop', { method: 'POST' })
export const resetSim = () => request('/sim/reset', { method: 'POST' })
