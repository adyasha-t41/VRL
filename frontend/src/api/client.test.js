import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from './client'

const BASE = 'http://localhost:8000'

function okJson(value) {
  return { ok: true, status: 200, text: async () => JSON.stringify(value) }
}

let fetchMock

beforeEach(() => {
  fetchMock = vi.fn().mockResolvedValue(okJson({ ok: true }))
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

const calledUrl = () => fetchMock.mock.calls.at(-1)[0]
const calledOpts = () => fetchMock.mock.calls.at(-1)[1]

describe('api client — URL building', () => {
  it('GET /hubs', async () => {
    await api.getHubs()
    expect(calledUrl()).toBe(`${BASE}/hubs`)
  })

  it('GET /trucks with and without hub_id', async () => {
    await api.getTrucks()
    expect(calledUrl()).toBe(`${BASE}/trucks`)
    await api.getTrucks(2)
    expect(calledUrl()).toBe(`${BASE}/trucks?hub_id=2`)
  })

  it('GET /trucks/{truck_no} url-encodes the id', async () => {
    await api.getTruck('KA 25 AB')
    expect(calledUrl()).toBe(`${BASE}/trucks/KA%2025%20AB`)
  })

  it('GET /alerts with status + hub_id', async () => {
    await api.getAlerts({ status: 'open', hubId: 3 })
    expect(calledUrl()).toBe(`${BASE}/alerts?status=open&hub_id=3`)
  })

  it('GET /alerts drops empty params', async () => {
    await api.getAlerts({})
    expect(calledUrl()).toBe(`${BASE}/alerts`)
  })

  it('GET /kpis with hub_id', async () => {
    await api.getKpis(1)
    expect(calledUrl()).toBe(`${BASE}/kpis?hub_id=1`)
  })
})

describe('api client — ack POST', () => {
  it('POSTs the reason to /alerts/{id}/ack', async () => {
    await api.ackAlert(9, 'no_driver')
    expect(calledUrl()).toBe(`${BASE}/alerts/9/ack`)
    const opts = calledOpts()
    expect(opts.method).toBe('POST')
    expect(opts.headers['Content-Type']).toBe('application/json')
    expect(JSON.parse(opts.body)).toEqual({ reason: 'no_driver' })
  })

  it('sends an empty object when no reason is given', async () => {
    await api.ackAlert(4)
    expect(JSON.parse(calledOpts().body)).toEqual({})
  })
})

describe('api client — responses', () => {
  it('parses JSON bodies', async () => {
    fetchMock.mockResolvedValueOnce(okJson([{ id: 1 }]))
    await expect(api.getAlerts()).resolves.toEqual([{ id: 1 }])
  })

  it('returns null for an empty body', async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      status: 204,
      text: async () => '',
    })
    await expect(api.ackAlert(1)).resolves.toBeNull()
  })

  it('throws with the status on a non-2xx response', async () => {
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 503,
      text: async () => '',
    })
    await expect(api.getKpis()).rejects.toMatchObject({ status: 503 })
  })
})
