import { describe, expect, it } from 'vitest'
import {
  computeKpis,
  dotKind,
  filterByHub,
  idleReasonCounts,
  idleTrucks,
  inboundTrucks,
  truckPosition,
} from './useDashboard'
import { HUB_BY_ID } from '@/data/fleet'

describe('truckPosition', () => {
  it('interpolates a moving truck at the midpoint of its route', () => {
    const a = HUB_BY_ID.pune
    const b = HUB_BY_ID.hubballi
    const pos = truckPosition({
      id: 'x',
      status: 'moving',
      from: 'pune',
      to: 'hubballi',
      progress: 0.5,
    })
    expect(pos.x).toBeCloseTo((a.x + b.x) / 2, 5)
    expect(pos.y).toBeCloseTo((a.y + b.y) / 2, 5)
  })

  it('places a hub truck near its hub (within jitter)', () => {
    const h = HUB_BY_ID.pune
    const pos = truckPosition({ id: 't8', status: 'idle', hub: 'pune' })
    expect(Math.abs(pos.x - h.x)).toBeLessThanOrEqual(4)
    expect(Math.abs(pos.y - h.y)).toBeLessThanOrEqual(4)
  })
})

describe('dotKind', () => {
  it('maps status to a map colour category', () => {
    expect(dotKind({ status: 'alert' })).toBe('alert')
    expect(dotKind({ status: 'moving' })).toBe('moving')
    expect(dotKind({ status: 'idle' })).toBe('idle')
    expect(dotKind({ status: 'dock' })).toBe('idle')
    expect(dotKind({ status: 'maintenance' })).toBe('idle')
  })
})

describe('idleTrucks', () => {
  const trucks = [
    { id: '1', status: 'idle', idleHours: 2 },
    { id: '2', status: 'moving' },
    { id: '3', status: 'idle', idleHours: 6 },
    { id: '4', status: 'idle', idleHours: 4 },
    { id: '5', status: 'dock', idleHours: 9 },
  ]

  it('keeps only idle trucks', () => {
    expect(idleTrucks(trucks).map((t) => t.id)).toEqual(['3', '4', '1'])
  })

  it('sorts longest idle first', () => {
    const hours = idleTrucks(trucks).map((t) => t.idleHours)
    expect(hours).toEqual([6, 4, 2])
  })
})

describe('inboundTrucks', () => {
  const trucks = [
    { id: 'a', status: 'moving', to: 'pune', etaMin: 90 },
    { id: 'b', status: 'moving', to: 'pune', etaMin: 20 },
    { id: 'c', status: 'alert', to: 'hubballi', etaMin: 45 },
    { id: 'd', status: 'idle', hub: 'pune' },
  ]

  it('returns moving + alert trucks sorted by soonest ETA for all hubs', () => {
    expect(inboundTrucks(trucks, 'all').map((t) => t.id)).toEqual([
      'b',
      'c',
      'a',
    ])
  })

  it('filters to a single destination hub', () => {
    expect(inboundTrucks(trucks, 'pune').map((t) => t.id)).toEqual(['b', 'a'])
  })
})

describe('idleReasonCounts', () => {
  it('counts idle trucks per reason across all four buckets', () => {
    const data = idleReasonCounts([
      { status: 'idle', reason: 'waiting_load' },
      { status: 'idle', reason: 'waiting_load' },
      { status: 'idle', reason: 'repair' },
      { status: 'moving', reason: 'waiting_load' }, // ignored (not idle)
    ])
    const byKey = Object.fromEntries(data.map((d) => [d.key, d.count]))
    expect(data).toHaveLength(4)
    expect(byKey.waiting_load).toBe(2)
    expect(byKey.repair).toBe(1)
    expect(byKey.no_driver).toBe(0)
    expect(byKey.docks_full).toBe(0)
  })
})

describe('computeKpis', () => {
  const trucks = [
    { status: 'idle', idleHours: 4 },
    { status: 'idle', idleHours: 6 },
    { status: 'dock', idleHours: 2 },
    { status: 'moving', onTime: true },
    { status: 'alert', onTime: false },
  ]
  const alerts = [
    { status: 'open' },
    { status: 'acknowledged' },
    { status: 'resolved' },
  ]

  it('derives the four headline KPIs', () => {
    const k = computeKpis(trucks, alerts)
    expect(k.idleNow).toBe(2)
    expect(k.atHubCount).toBe(3) // idle + idle + dock
    expect(k.avgHours).toBeCloseTo((4 + 6 + 2) / 3, 5)
    expect(k.onTimePct).toBe(50) // 1 of 2 departed trucks on time
    expect(k.openAlerts).toBe(2) // open + acknowledged, not resolved
    expect(k.acknowledged).toBe(1)
  })

  it('reports 100% on-time and 0 idle for an empty fleet', () => {
    const k = computeKpis([], [])
    expect(k.idleNow).toBe(0)
    expect(k.onTimePct).toBe(100)
    expect(k.avgHours).toBe(0)
    expect(k.openAlerts).toBe(0)
  })
})

describe('filterByHub', () => {
  const items = [{ hub: 'pune' }, { hub: 'hubballi' }]
  it('returns all when filter is "all"', () => {
    expect(filterByHub(items, 'all', (i) => i.hub)).toHaveLength(2)
  })
  it('filters to the chosen hub', () => {
    expect(filterByHub(items, 'pune', (i) => i.hub)).toEqual([{ hub: 'pune' }])
  })
})
