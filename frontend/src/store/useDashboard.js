import { useCallback, useEffect, useRef, useState } from 'react'
import {
  DOCK_PLAN,
  HUB_BY_ID,
  IDLE_REASONS,
  INITIAL_ALERTS,
  INITIAL_TRUCKS,
} from '@/data/fleet'

const HUB_STATUSES = new Set(['idle', 'dock', 'maintenance'])

// Deterministic tiny jitter so stacked trucks at a hub don't fully overlap.
function jitter(id, axis) {
  let h = 0
  for (const ch of id + axis) h = (h * 31 + ch.charCodeAt(0)) % 1000
  return (h / 1000 - 0.5) * 7 // +/- 3.5 map-%
}

/** Map position (x,y in map-%) for any truck. */
export function truckPosition(t) {
  if (HUB_STATUSES.has(t.status)) {
    const h = HUB_BY_ID[t.hub]
    return { x: h.x + jitter(t.id, 'x'), y: h.y + jitter(t.id, 'y') }
  }
  const a = HUB_BY_ID[t.from]
  const b = HUB_BY_ID[t.to]
  return {
    x: a.x + (b.x - a.x) * t.progress,
    y: a.y + (b.y - a.y) * t.progress,
  }
}

/** Visual category for the map dot and legend. */
export function dotKind(t) {
  if (t.status === 'alert') return 'alert' // red
  if (t.status === 'moving') return 'moving' // green
  return 'idle' // orange (idle / dock / maintenance)
}

const SPEED_FACTOR = { paused: 0, '1x': 1, '4x': 4 }

export function useDashboard() {
  const [trucks, setTrucks] = useState(INITIAL_TRUCKS)
  const [alerts, setAlerts] = useState(INITIAL_ALERTS)
  const [speed, setSpeed] = useState('1x')
  const [now, setNow] = useState(() => new Date())
  const speedRef = useRef(speed)
  useEffect(() => {
    speedRef.current = speed
  }, [speed])

  // Wall clock ticks every second regardless of sim speed.
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000)
    return () => clearInterval(id)
  }, [])

  // Simulation tick.
  useEffect(() => {
    const id = setInterval(() => {
      const m = SPEED_FACTOR[speedRef.current]
      if (m === 0) return

      setTrucks((prev) =>
        prev.map((t) => {
          const n = { ...t }
          if (t.status === 'moving') {
            n.progress = t.progress + 0.012 * m
            n.etaMin = Math.max(0, (t.etaMin ?? 0) - m)
            if (n.progress >= 1) {
              // Arrived -> dock, parcels now "At hub".
              n.progress = 1
              n.status = 'dock'
              n.hub = t.to
              n.idleHours = 0
              n.etaMin = 0
            }
          } else if (t.status === 'alert' && t.alertType === 'gps_offline') {
            n.lastPingMin = (t.lastPingMin ?? 0) + m
          } else if (HUB_STATUSES.has(t.status) && t.status !== 'maintenance') {
            n.idleHours = +((t.idleHours ?? 0) + 0.03 * m).toFixed(2)
          }
          return n
        }),
      )

      setAlerts((prev) =>
        prev.map((a) =>
          a.status === 'resolved' ? a : { ...a, ageMin: a.ageMin + m },
        ),
      )
    }, 1000)
    return () => clearInterval(id)
  }, [])

  const ackAlert = useCallback((id) => {
    setAlerts((prev) =>
      prev.map((a) =>
        a.id === id && a.status === 'open'
          ? { ...a, status: 'acknowledged' }
          : a,
      ),
    )
  }, [])

  const resolveAlert = useCallback((id) => {
    setAlerts((prev) =>
      prev.map((a) => (a.id === id ? { ...a, status: 'resolved' } : a)),
    )
  }, [])

  return {
    trucks,
    alerts,
    speed,
    setSpeed,
    now,
    ackAlert,
    resolveAlert,
  }
}

// --- Derivations (pure; given the full fleet + a hub filter) ----------------

export function filterByHub(items, hubFilter, keyFn) {
  if (hubFilter === 'all') return items
  return items.filter((it) => keyFn(it) === hubFilter)
}

export function computeKpis(trucks, alerts) {
  const atHub = trucks.filter((t) => HUB_STATUSES.has(t.status))
  const idle = trucks.filter((t) => t.status === 'idle')
  const parked = trucks.filter(
    (t) => t.status === 'idle' || t.status === 'dock',
  )
  const avgHours = parked.length
    ? parked.reduce((s, t) => s + (t.idleHours ?? 0), 0) / parked.length
    : 0

  const departed = trucks.filter(
    (t) => t.status === 'moving' || t.status === 'alert',
  )
  const onTime = departed.filter((t) => t.onTime).length
  const onTimePct = departed.length
    ? Math.round((onTime / departed.length) * 100)
    : 100

  const unresolved = alerts.filter((a) => a.status !== 'resolved')
  const acknowledged = alerts.filter((a) => a.status === 'acknowledged').length

  return {
    idleNow: idle.length,
    atHubCount: atHub.length,
    avgHours: avgHours,
    onTimePct,
    openAlerts: unresolved.length,
    acknowledged,
  }
}

export function idleTrucks(trucks) {
  return trucks
    .filter((t) => t.status === 'idle')
    .slice()
    .sort((a, b) => (b.idleHours ?? 0) - (a.idleHours ?? 0))
}

export function inboundTrucks(trucks, hubFilter) {
  let list = trucks.filter((t) => t.status === 'moving' || t.status === 'alert')
  if (hubFilter !== 'all') list = list.filter((t) => t.to === hubFilter)
  return list.slice().sort((a, b) => (a.etaMin ?? 1e9) - (b.etaMin ?? 1e9))
}

export function idleReasonCounts(trucks) {
  const counts = Object.fromEntries(IDLE_REASONS.map((r) => [r.key, 0]))
  for (const t of trucks) {
    if (t.status === 'idle' && t.reason && t.reason in counts) {
      counts[t.reason] += 1
    }
  }
  return IDLE_REASONS.map((r) => ({ ...r, count: counts[r.key] }))
}

export function dockPlan(hubId) {
  return DOCK_PLAN[hubId]
}

export { HUB_STATUSES }
