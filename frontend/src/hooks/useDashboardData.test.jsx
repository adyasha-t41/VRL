import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// Mock the API client so the hook never hits the network.
vi.mock('@/api/client', () => ({
  api: {
    base: 'http://localhost:8000',
    getHubs: vi.fn(),
    getTrucks: vi.fn(),
    getKpis: vi.fn(),
    getAlerts: vi.fn(),
    ackAlert: vi.fn(),
  },
}))

// Replace only the simulation hook (which runs timers) with a stable stub,
// keeping the real pure derivations used by the mock view-model.
vi.mock('@/store/useDashboard', async (importActual) => {
  const actual = await importActual()
  return {
    ...actual,
    useDashboard: () => ({
      trucks: [],
      alerts: [],
      speed: '1x',
      setSpeed: vi.fn(),
      now: new Date('2026-12-09T10:00:00Z'),
      ackAlert: vi.fn(),
    }),
  }
})

import { api } from '@/api/client'
import { useDashboardData } from './useDashboardData'

const HUBS = [
  { id: 1, name: 'Hubballi' },
  { id: 2, name: 'Pune' },
]
const TRUCKS = [
  {
    truck_no: 'T1',
    status: 'at_hub',
    is_idle: true,
    hub_id: 1,
    hub_name: 'Hubballi',
    minutes_at_hub: 120,
    load_pct: 0,
    delay_reason: 'waiting_load',
    owner_role: 'hub_manager',
  },
  {
    truck_no: 'T2',
    status: 'in_transit',
    origin_hub_name: 'Pune',
    destination_hub_name: 'Hubballi',
    eta_minutes: 40,
    load_pct: 60,
  },
]
const KPIS = {
  idle_trucks: 1,
  at_hub: 1,
  avg_minutes_at_hub: 120,
  on_time_departure_pct: 80,
  open_alerts: 1,
  acknowledged_alerts: 0,
  delay_reason_counts: { waiting_load: 1 },
}
const ALERTS = [
  {
    id: 7,
    truck_no: 'T1',
    type: 'held_at_hub',
    status: 'open',
    hub_id: 1,
    hub_name: 'Hubballi',
    owner_role: 'hub_manager',
    is_escalated: false,
    age_minutes: 30,
  },
]

function wireLive() {
  api.getHubs.mockResolvedValue(HUBS)
  api.getTrucks.mockResolvedValue(TRUCKS)
  api.getKpis.mockResolvedValue(KPIS)
  api.getAlerts.mockResolvedValue(ALERTS)
  api.ackAlert.mockResolvedValue({})
}

beforeEach(() => {
  vi.clearAllMocks()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('useDashboardData — live sync', () => {
  it('polls the backend and exposes a live view-model', async () => {
    wireLive()
    const { result } = renderHook(() => useDashboardData('all'))

    await waitFor(() => expect(result.current.source).toBe('live'))
    expect(result.current.connected).toBe(true)
    expect(api.getHubs).toHaveBeenCalled()
    expect(api.getKpis).toHaveBeenCalled()
    expect(api.getAlerts).toHaveBeenCalled()

    expect(result.current.kpis.idleNow).toBe(1)
    expect(result.current.hubs).toHaveLength(2)
    expect(result.current.idleRows[0].plate).toBe('T1')
    expect(result.current.inbound[0].plate).toBe('T2')
    expect(result.current.alerts[0].typeLabel).toBe('Held at hub')
  })

  it('passes the selected hub_id to the hub-scoped endpoints', async () => {
    wireLive()
    const { result } = renderHook(() => useDashboardData('2'))

    await waitFor(() => expect(result.current.source).toBe('live'))
    expect(api.getKpis).toHaveBeenCalledWith(2)
    expect(api.getAlerts).toHaveBeenCalledWith({ hubId: 2 })
  })
})

describe('useDashboardData — fallback', () => {
  it('falls back to the mock demo when the backend is unreachable', async () => {
    api.getHubs.mockRejectedValue(new Error('network down'))
    const { result } = renderHook(() => useDashboardData('all'))

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.source).toBe('mock')
    expect(result.current.connected).toBe(false)
    expect(result.current.error).toBeInstanceOf(Error)
    // The view-model is still present (from the simulation).
    expect(result.current.kpis).toBeDefined()
  })
})

describe('useDashboardData — ack', () => {
  it('calls the ack endpoint when connected to the backend', async () => {
    wireLive()
    const { result } = renderHook(() => useDashboardData('all'))
    await waitFor(() => expect(result.current.connected).toBe(true))

    await act(async () => {
      await result.current.ackAlert(7, 'no_driver')
    })
    expect(api.ackAlert).toHaveBeenCalledWith(7, 'no_driver')
  })
})
