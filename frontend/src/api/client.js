// Thin client for the VRL Control Tower backend (FastAPI on :8000).
// Base URL comes from VITE_API_BASE_URL so it can point at ngrok/staging.

const BASE =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, '') ||
  'http://localhost:8000'

async function request(path, options) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { Accept: 'application/json', ...(options?.headers || {}) },
    ...options,
  })
  if (!res.ok) {
    const err = new Error(`${path} -> ${res.status}`)
    err.status = res.status
    throw err
  }
  // 204/empty guard
  const text = await res.text()
  return text ? JSON.parse(text) : null
}

function qs(params) {
  const entries = Object.entries(params).filter(
    ([, v]) => v !== undefined && v !== null && v !== '',
  )
  if (entries.length === 0) return ''
  const sp = new URLSearchParams()
  for (const [k, v] of entries) sp.set(k, String(v))
  return `?${sp.toString()}`
}

export const api = {
  base: BASE,

  // GET /hubs
  getHubs: () => request('/hubs'),

  // GET /trucks?hub_id=
  getTrucks: (hubId) => request(`/trucks${qs({ hub_id: hubId })}`),

  // GET /trucks/{truck_no}
  getTruck: (truckNo) => request(`/trucks/${encodeURIComponent(truckNo)}`),

  // GET /alerts?status=&hub_id=
  getAlerts: ({ status, hubId } = {}) =>
    request(`/alerts${qs({ status, hub_id: hubId })}`),

  // GET /kpis?hub_id=
  getKpis: (hubId) => request(`/kpis${qs({ hub_id: hubId })}`),

  // POST /alerts/{id}/ack  (optional { reason })
  ackAlert: (alertId, reason) =>
    request(`/alerts/${alertId}/ack`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(reason ? { reason } : {}),
    }),

  // GET /health
  getHealth: () => request('/health'),
}
