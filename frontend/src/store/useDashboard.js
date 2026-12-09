import { useCallback, useEffect, useRef, useState } from 'react'
import {
  getAlerts,
  getConfig,
  getHubs,
  getKpis,
  getMessages,
  getSim,
  getTrucks,
  resetSim,
  sendMockIncoming,
  startSim,
  stopSim,
} from '@/lib/api'
import { DELAY_REASONS, ownerLabel } from '@/data/labels'

export const POLL_MS = 5000

const EMPTY = {
  hubs: [],
  trucks: [],
  alerts: [],
  kpis: null,
  sim: null,
  messages: [],
  whatsappMode: null,
}

/** Backend hub id for the dropdown value ('all' means no filter). */
const hubIdOf = (hubFilter) => (hubFilter === 'all' ? undefined : +hubFilter)

/**
 * Live dashboard data, polled from the backend.
 * hubFilter is 'all' or a hub id; the backend does the hub filtering.
 */
export function useDashboard(hubFilter) {
  const [data, setData] = useState(EMPTY)
  const [fetchedAt, setFetchedAt] = useState(() => Date.now())
  const [error, setError] = useState(null)
  const [nowMs, setNowMs] = useState(() => Date.now())
  const latest = useRef(0)
  const mode = useRef(null) // GET /config is only asked until it answers

  const refresh = useCallback(async () => {
    const id = ++latest.current
    const hubId = hubIdOf(hubFilter)
    try {
      const [hubs, trucks, alerts, kpis, sim, messages, config] =
        await Promise.all([
          getHubs(),
          getTrucks(hubId),
          getAlerts(hubId),
          getKpis(hubId),
          getSim(),
          getMessages(),
          mode.current ? null : getConfig(),
        ])
      if (config) mode.current = config.whatsapp_mode
      if (id !== latest.current) return // a newer request superseded this one
      setData({
        hubs,
        trucks,
        alerts,
        kpis,
        sim,
        messages,
        whatsappMode: mode.current,
      })
      setFetchedAt(Date.now())
      setError(null)
    } catch (e) {
      if (id === latest.current) setError(e.message)
    }
  }, [hubFilter])

  useEffect(() => {
    const first = setTimeout(refresh, 0)
    const id = setInterval(refresh, POLL_MS)
    return () => {
      clearTimeout(first)
      clearInterval(id)
    }
  }, [refresh])

  // Re-render every second so the clock between polls keeps moving.
  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  /** Run a sim control call, then show the new state straight away. */
  const control = useCallback(
    async (call) => {
      try {
        await call()
        await refresh()
      } catch (e) {
        setError(e.message)
      }
    },
    [refresh],
  )

  const setSpeed = useCallback(
    (speed) =>
      control(() => (speed === 'paused' ? stopSim() : startSim(speed))),
    [control],
  )
  const resetDemo = useCallback(() => control(resetSim), [control])

  /** Send a pretend WhatsApp message; resolves the bot's reply. Errors propagate. */
  const sendReply = useCallback(
    async (phone, body) => {
      const { reply } = await sendMockIncoming(phone, body)
      await refresh()
      return reply
    },
    [refresh],
  )

  return {
    ...data,
    error,
    clock: simClock(data.sim, fetchedAt, nowMs),
    setSpeed,
    resetDemo,
    sendReply,
  }
}

// --- Derivations (pure; they only reshape what the backend sent) ------------

/**
 * Simulated "now" for the header. The backend clock advances `factor` times
 * faster while the sim runs and in real time otherwise, so we extend the last
 * reading by the time since it was fetched.
 */
export function simClock(sim, fetchedAt, nowMs) {
  if (!sim) return null
  const factor = sim.running ? sim.factor : 1
  return new Date(
    new Date(sim.simulated_time).getTime() + (nowMs - fetchedAt) * factor,
  )
}

/** Idle trucks, longest wait first (the backend has already applied any hub filter). */
export function idleTrucks(trucks) {
  return trucks
    .filter((t) => t.is_idle)
    .sort((a, b) => (b.minutes_at_hub ?? 0) - (a.minutes_at_hub ?? 0))
}

/** Trucks on the road towards a hub (any hub when none is chosen), soonest first. */
export function inboundTrucks(trucks, hubName) {
  return trucks
    .filter(
      (t) =>
        (t.status === 'in_transit' || t.status === 'stopped') &&
        t.destination_hub_name &&
        (!hubName || t.destination_hub_name === hubName),
    )
    .sort((a, b) => (a.eta_minutes ?? 1e9) - (b.eta_minutes ?? 1e9))
}

/** Chart rows from /kpis: every delay reason with its count of idle trucks. */
export function idleReasonCounts(kpis) {
  const counts = kpis?.delay_reason_counts ?? {}
  return DELAY_REASONS.map((r) => ({ ...r, count: counts[r.key] ?? 0 }))
}

/**
 * Who we can pretend to be: one entry per distinct phone that outgoing
 * messages were sent to, labelled with the role(s) those messages carried.
 */
export function recipients(messages) {
  const byPhone = new Map()
  for (const m of messages) {
    if (m.direction !== 'outbound') continue
    const roles = byPhone.get(m.phone) ?? []
    const role = ownerLabel(m.role)
    if (m.role && !roles.includes(role)) roles.push(role)
    byPhone.set(m.phone, roles)
  }
  return [...byPhone].map(([phone, roles]) => ({
    phone,
    label: roles.length ? `${roles.join(' / ')} · ${phone}` : phone,
  }))
}
