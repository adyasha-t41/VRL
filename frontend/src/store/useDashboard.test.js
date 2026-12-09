import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  POLL_MS,
  idleReasonCounts,
  idleTrucks,
  inboundTrucks,
  recipients,
  simClock,
  useDashboard,
} from './useDashboard'

const truck = (over) => ({
  truck_no: 'T',
  status: 'at_hub',
  is_idle: false,
  hub_id: 1,
  minutes_at_hub: 0,
  destination_hub_name: null,
  eta_minutes: null,
  ...over,
})

describe('idleTrucks', () => {
  const trucks = [
    truck({ truck_no: 'A', is_idle: true, minutes_at_hub: 120 }),
    truck({ truck_no: 'B', is_idle: true, minutes_at_hub: 300 }),
    truck({ truck_no: 'C', is_idle: false, minutes_at_hub: 500 }),
    truck({ truck_no: 'D', is_idle: true, minutes_at_hub: 200 }),
  ]

  it('keeps only idle trucks, longest wait first', () => {
    expect(idleTrucks(trucks).map((t) => t.truck_no)).toEqual(['B', 'D', 'A'])
  })

  it('does not change the order of the list it was given', () => {
    const before = trucks.map((t) => t.truck_no)
    idleTrucks(trucks)
    expect(trucks.map((t) => t.truck_no)).toEqual(before)
  })
})

describe('inboundTrucks', () => {
  const trucks = [
    truck({
      truck_no: 'A',
      status: 'in_transit',
      destination_hub_name: 'Pune',
      eta_minutes: 90,
    }),
    truck({
      truck_no: 'B',
      status: 'stopped',
      destination_hub_name: 'Pune',
      eta_minutes: 30,
    }),
    truck({
      truck_no: 'C',
      status: 'in_transit',
      destination_hub_name: 'Belgaum',
      eta_minutes: 10,
    }),
    truck({ truck_no: 'D', status: 'at_hub', destination_hub_name: 'Pune' }),
    truck({ truck_no: 'E', status: 'in_transit', destination_hub_name: null }),
  ]

  it('lists moving and stopped trucks with a destination, soonest first', () => {
    expect(inboundTrucks(trucks, null).map((t) => t.truck_no)).toEqual([
      'C',
      'B',
      'A',
    ])
  })

  it('narrows to the chosen destination hub', () => {
    expect(inboundTrucks(trucks, 'Pune').map((t) => t.truck_no)).toEqual([
      'B',
      'A',
    ])
  })
})

describe('idleReasonCounts', () => {
  it('returns every delay reason with its count from /kpis', () => {
    const rows = idleReasonCounts({
      delay_reason_counts: { waiting_load: 2, no_driver: 1 },
    })
    expect(rows.map((r) => r.key)).toEqual([
      'waiting_load',
      'no_driver',
      'docks_full',
      'leaving_now',
      'ready',
      'no_reply',
    ])
    expect(rows.find((r) => r.key === 'waiting_load').count).toBe(2)
    expect(rows.find((r) => r.key === 'docks_full').count).toBe(0)
  })

  it('returns zero counts before /kpis has loaded', () => {
    expect(idleReasonCounts(null).every((r) => r.count === 0)).toBe(true)
  })
})

describe('simClock', () => {
  const at = '2026-12-09T03:00:00Z'

  it('is null until the sim status has loaded', () => {
    expect(simClock(null, 0, 0)).toBeNull()
  })

  it('runs at the sim factor while the simulation is running', () => {
    const sim = { running: true, factor: 300, simulated_time: at }
    // 10 real seconds later = 3000 simulated seconds = 50 minutes
    expect(simClock(sim, 1000, 11000).toISOString()).toBe(
      '2026-12-09T03:50:00.000Z',
    )
  })

  it('runs in real time while the simulation is paused', () => {
    const sim = { running: false, factor: 300, simulated_time: at }
    expect(simClock(sim, 1000, 11000).toISOString()).toBe(
      '2026-12-09T03:00:10.000Z',
    )
  })
})

describe('useDashboard', () => {
  let calls
  let simState

  function respond(url, options = {}) {
    const { pathname, searchParams } = new URL(url)
    calls.push({
      method: options.method ?? 'GET',
      path: pathname,
      hubId: searchParams.get('hub_id'),
      body: options.body ? JSON.parse(options.body) : undefined,
    })
    const bodies = {
      '/hubs': [{ id: 1, name: 'Hubballi' }],
      '/trucks': [truck({ truck_no: 'KA25CD5678', is_idle: true })],
      '/alerts': [{ id: 1, status: 'open' }],
      '/kpis': { idle_trucks: 1, open_alerts: 1 },
      '/messages': [
        { id: 1, direction: 'outbound', phone: '+91111', role: 'hub_manager' },
      ],
      '/config': { whatsapp_mode: 'mock' },
      '/whatsapp/mock/incoming': { reply: 'Got it.' },
      '/sim/status': simState,
      '/sim/start': simState,
      '/sim/stop': simState,
      '/sim/reset': simState,
    }
    return Promise.resolve({
      ok: true,
      status: 200,
      json: () => bodies[pathname],
    })
  }

  beforeEach(() => {
    calls = []
    simState = {
      running: false,
      factor: 1,
      simulated_time: '2026-12-09T03:00:00Z',
    }
    vi.stubGlobal('fetch', vi.fn(respond))
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('loads hubs, trucks, alerts, kpis and sim status from the backend', async () => {
    const { result } = renderHook(() => useDashboard('all'))
    await waitFor(() => expect(result.current.kpis).not.toBeNull())
    expect(result.current.hubs).toEqual([{ id: 1, name: 'Hubballi' }])
    expect(result.current.trucks[0].truck_no).toBe('KA25CD5678')
    expect(result.current.alerts).toHaveLength(1)
    expect(result.current.sim.running).toBe(false)
    expect(result.current.error).toBeNull()
    expect(calls.every((c) => c.hubId === null)).toBe(true)
  })

  it('asks the backend to filter by hub_id when a hub is chosen', async () => {
    const { result } = renderHook(() => useDashboard('1'))
    await waitFor(() => expect(result.current.kpis).not.toBeNull())
    const filtered = calls.filter((c) =>
      ['/trucks', '/alerts', '/kpis'].includes(c.path),
    )
    expect(filtered).toHaveLength(3)
    expect(filtered.every((c) => c.hubId === '1')).toBe(true)
  })

  it('polls again every POLL_MS', async () => {
    vi.useFakeTimers()
    renderHook(() => useDashboard('all'))
    await act(() => vi.advanceTimersByTimeAsync(0))
    const first = calls.filter((c) => c.path === '/kpis').length
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS))
    expect(calls.filter((c) => c.path === '/kpis').length).toBe(first + 1)
  })

  it('starts the sim at the chosen factor, then refreshes', async () => {
    const { result } = renderHook(() => useDashboard('all'))
    await waitFor(() => expect(result.current.kpis).not.toBeNull())
    calls.length = 0
    simState = { ...simState, running: true, factor: 300 }
    await act(() => result.current.setSpeed(300))
    expect(calls[0]).toMatchObject({
      method: 'POST',
      path: '/sim/start',
      body: { factor: 300 },
    })
    expect(calls.some((c) => c.path === '/kpis')).toBe(true)
    expect(result.current.sim.factor).toBe(300)
  })

  it('stops the sim on Pause and resets the demo on request', async () => {
    const { result } = renderHook(() => useDashboard('all'))
    await waitFor(() => expect(result.current.kpis).not.toBeNull())
    calls.length = 0
    await act(() => result.current.setSpeed('paused'))
    expect(calls[0]).toMatchObject({ method: 'POST', path: '/sim/stop' })
    calls.length = 0
    await act(() => result.current.resetDemo())
    expect(calls[0]).toMatchObject({ method: 'POST', path: '/sim/reset' })
  })

  it('reports an error when the backend cannot be reached', async () => {
    fetch.mockRejectedValue(new TypeError('Failed to fetch'))
    const { result } = renderHook(() => useDashboard('all'))
    await waitFor(() =>
      expect(result.current.error).toMatch(/Can't reach the backend/),
    )
  })

  it('reports an error on an HTTP failure', async () => {
    fetch.mockResolvedValue({ ok: false, status: 500, json: () => ({}) })
    const { result } = renderHook(() => useDashboard('all'))
    await waitFor(() => expect(result.current.error).toMatch(/500/))
  })

  it('loads the message log and the whatsapp mode, asking /config only once', async () => {
    vi.useFakeTimers()
    const { result } = renderHook(() => useDashboard('all'))
    await act(() => vi.advanceTimersByTimeAsync(0))
    expect(result.current.messages).toHaveLength(1)
    expect(result.current.whatsappMode).toBe('mock')
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS * 2))
    expect(calls.filter((c) => c.path === '/messages').length).toBe(3)
    expect(calls.filter((c) => c.path === '/config').length).toBe(1)
  })

  it('sends a mock reply as the chosen phone, refreshes and returns the bot reply', async () => {
    const { result } = renderHook(() => useDashboard('all'))
    await waitFor(() => expect(result.current.kpis).not.toBeNull())
    calls.length = 0
    let reply
    await act(async () => {
      reply = await result.current.sendReply('+91111', 'ack 1')
    })
    expect(reply).toBe('Got it.')
    expect(calls[0]).toMatchObject({
      method: 'POST',
      path: '/whatsapp/mock/incoming',
      body: { from_phone: '+91111', body: 'ack 1' },
    })
    expect(calls.some((c) => c.path === '/messages')).toBe(true)
  })

  it('lets a failed mock reply reach the caller instead of hiding it', async () => {
    const { result } = renderHook(() => useDashboard('all'))
    await waitFor(() => expect(result.current.kpis).not.toBeNull())
    fetch.mockResolvedValue({ ok: false, status: 404, json: () => ({}) })
    await expect(result.current.sendReply('+91111', 'ack 1')).rejects.toThrow(
      '404',
    )
  })
})

describe('recipients', () => {
  const msg = (over) => ({
    direction: 'outbound',
    phone: '+91111',
    role: null,
    ...over,
  })

  it('lists each outgoing phone once, labelled by role', () => {
    const list = recipients([
      msg({ phone: '+91111', role: 'hub_manager' }),
      msg({ phone: '+91111', role: 'hub_manager' }),
      msg({ phone: '+92222', role: 'fleet_manager' }),
    ])
    expect(list).toEqual([
      { phone: '+91111', label: 'Hub mgr · +91111' },
      { phone: '+92222', label: 'Fleet mgr · +92222' },
    ])
  })

  it('joins every role one phone received (e.g. one demo number for all)', () => {
    const list = recipients([
      msg({ role: 'hub_manager' }),
      msg({ role: 'fleet_manager' }),
    ])
    expect(list).toEqual([
      { phone: '+91111', label: 'Hub mgr / Fleet mgr · +91111' },
    ])
  })

  it('uses just the number when the message has no role', () => {
    expect(recipients([msg({ role: null })])).toEqual([
      { phone: '+91111', label: '+91111' },
    ])
  })

  it('ignores incoming messages and handles an empty log', () => {
    expect(
      recipients([msg({ direction: 'inbound', phone: '+93333' })]),
    ).toEqual([])
    expect(recipients([])).toEqual([])
  })
})
