import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  API_BASE,
  getAlerts,
  getConfig,
  getHubs,
  getMessages,
  sendMockIncoming,
  startSim,
  stopSim,
} from './api'

function ok(body) {
  return Promise.resolve({ ok: true, status: 200, json: () => body })
}

describe('api', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => ok([])),
    )
  })
  afterEach(() => vi.unstubAllGlobals())

  it('calls the backend base URL', async () => {
    await getHubs()
    expect(fetch).toHaveBeenCalledWith(`${API_BASE}/hubs`, { method: 'GET' })
  })

  it('adds hub_id only when one is given', async () => {
    await getAlerts()
    expect(fetch.mock.calls[0][0]).toBe(`${API_BASE}/alerts`)
    await getAlerts(3)
    expect(fetch.mock.calls[1][0]).toBe(`${API_BASE}/alerts?hub_id=3`)
  })

  it('posts the factor as JSON to /sim/start', async () => {
    await startSim(300)
    const [url, options] = fetch.mock.calls[0]
    expect(url).toBe(`${API_BASE}/sim/start`)
    expect(options.method).toBe('POST')
    expect(JSON.parse(options.body)).toEqual({ factor: 300 })
    expect(options.headers['Content-Type']).toBe('application/json')
  })

  it('posts /sim/stop without a body', async () => {
    await stopSim()
    expect(fetch.mock.calls[0][1]).toEqual({ method: 'POST' })
  })

  it('throws a readable error when the backend is down', async () => {
    fetch.mockRejectedValue(new TypeError('Failed to fetch'))
    await expect(getHubs()).rejects.toThrow(/Can't reach the backend/)
  })

  it('throws on a non-2xx response', async () => {
    fetch.mockResolvedValue({ ok: false, status: 422, json: () => ({}) })
    await expect(startSim(5000)).rejects.toThrow('POST /sim/start failed (422)')
  })

  it('reads the message log and the config', async () => {
    await getMessages()
    await getConfig()
    expect(fetch.mock.calls.map((c) => c[0])).toEqual([
      `${API_BASE}/messages`,
      `${API_BASE}/config`,
    ])
  })

  it('posts a mock incoming message with from_phone and body', async () => {
    await sendMockIncoming('+919000000002', 'ack 1')
    const [url, options] = fetch.mock.calls[0]
    expect(url).toBe(`${API_BASE}/whatsapp/mock/incoming`)
    expect(options.method).toBe('POST')
    expect(JSON.parse(options.body)).toEqual({
      from_phone: '+919000000002',
      body: 'ack 1',
    })
  })
})
