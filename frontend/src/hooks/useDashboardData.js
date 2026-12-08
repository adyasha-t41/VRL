import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '@/api/client'
import { buildLiveViewModel } from '@/api/normalize'
import { buildMockViewModel } from '@/data/viewModel'
import { useDashboard } from '@/store/useDashboard'

const POLL_MS = 5000
const FORCE_MOCK = import.meta.env.VITE_USE_MOCK === 'true'

/**
 * Single source of dashboard data. Polls the backend every 5s and returns a
 * normalized view-model; if the backend is unreachable (or VITE_USE_MOCK is
 * set) it transparently falls back to the local mock simulation.
 */
export function useDashboardData(hubFilter) {
  // Mock simulation always runs: it provides the wall clock + demo speed and
  // is the offline fallback.
  const mock = useDashboard()

  const [live, setLive] = useState(null)
  const [connected, setConnected] = useState(false)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(!FORCE_MOCK)
  const pollRef = useRef(null)

  const fetchOnce = useCallback(async (filter) => {
    const hubs = await api.getHubs()
    const hubId =
      filter === 'all'
        ? undefined
        : hubs.find((h) => String(h.id) === String(filter))?.id
    const [trucks, kpis, alerts] = await Promise.all([
      api.getTrucks(),
      api.getKpis(hubId),
      api.getAlerts({ hubId }),
    ])
    return { hubs, trucks, kpis, alerts }
  }, [])

  useEffect(() => {
    if (FORCE_MOCK) return
    let cancelled = false

    const run = async () => {
      try {
        const data = await fetchOnce(hubFilter)
        if (cancelled) return
        setLive(data)
        setConnected(true)
        setError(null)
      } catch (e) {
        if (cancelled) return
        setConnected(false)
        setError(e)
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    run()
    pollRef.current = setInterval(run, POLL_MS)
    return () => {
      cancelled = true
      clearInterval(pollRef.current)
    }
  }, [hubFilter, fetchOnce])

  const ackAlert = useCallback(
    async (id, reason) => {
      if (connected) {
        try {
          await api.ackAlert(id, reason)
          const data = await fetchOnce(hubFilter) // refresh immediately
          setLive(data)
        } catch (e) {
          setError(e)
        }
      } else {
        mock.ackAlert(id)
      }
    },
    [connected, fetchOnce, hubFilter, mock],
  )

  const useLive = connected && live
  const vm = useLive
    ? buildLiveViewModel(live, hubFilter)
    : buildMockViewModel(
        { trucks: mock.trucks, alerts: mock.alerts },
        hubFilter,
      )

  return {
    ...vm,
    source: useLive ? 'live' : 'mock',
    connected,
    error,
    loading,
    apiBase: api.base,
    now: mock.now,
    speed: mock.speed,
    setSpeed: mock.setSpeed,
    ackAlert,
  }
}
