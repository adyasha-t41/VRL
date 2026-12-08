import { useEffect, useMemo, useState } from 'react'
import { TopBar } from '@/components/dashboard/TopBar'
import { KpiCards } from '@/components/dashboard/KpiCards'
import { IdleTrucksTable } from '@/components/dashboard/IdleTrucksTable'
import { AlertFeed } from '@/components/dashboard/AlertFeed'
import { InboundPanel } from '@/components/dashboard/InboundPanel'
import { IdleReasonsChart } from '@/components/dashboard/IdleReasonsChart'
import {
  computeKpis,
  idleReasonCounts,
  idleTrucks,
  inboundTrucks,
  useDashboard,
} from '@/store/useDashboard'

function useDarkMode() {
  const [dark, setDark] = useState(true)
  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
  }, [dark])
  return [dark, () => setDark((d) => !d)]
}

export default function App() {
  const { trucks, alerts, speed, setSpeed, now } = useDashboard()
  const [hubFilter, setHubFilter] = useState('all')
  const [dark, toggleDark] = useDarkMode()

  // Trucks relevant to the selected hub (parked there, or routed to/from it).
  const hubTrucks = useMemo(() => {
    if (hubFilter === 'all') return trucks
    return trucks.filter(
      (t) => t.hub === hubFilter || t.from === hubFilter || t.to === hubFilter,
    )
  }, [trucks, hubFilter])

  const hubAlerts = useMemo(() => {
    if (hubFilter === 'all') return alerts
    return alerts.filter((a) => a.hub === hubFilter)
  }, [alerts, hubFilter])

  const kpis = useMemo(
    () => computeKpis(hubTrucks, hubAlerts),
    [hubTrucks, hubAlerts],
  )
  const idleRows = useMemo(
    () => idleTrucks(hubFilter === 'all' ? trucks : hubTrucks),
    [trucks, hubTrucks, hubFilter],
  )
  const inbound = useMemo(
    () => inboundTrucks(trucks, hubFilter),
    [trucks, hubFilter],
  )
  const reasons = useMemo(
    () => idleReasonCounts(hubFilter === 'all' ? trucks : hubTrucks),
    [trucks, hubTrucks, hubFilter],
  )

  return (
    <div className="min-h-screen bg-background">
      <TopBar
        hubFilter={hubFilter}
        onHubChange={setHubFilter}
        speed={speed}
        onSpeedChange={setSpeed}
        now={now}
        dark={dark}
        onToggleDark={toggleDark}
      />

      <main className="mx-auto max-w-[1500px] space-y-5 px-4 py-5 sm:px-6 sm:py-6">
        {/* KPI row */}
        <KpiCards kpis={kpis} />

        {/* Idle trucks + alert feed — scroll within a fixed height */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
          <div className="h-[520px] lg:col-span-2">
            <IdleTrucksTable rows={idleRows} />
          </div>
          <div className="h-[520px] lg:col-span-1">
            <AlertFeed alerts={hubAlerts} />
          </div>
        </div>

        {/* Inbound + why trucks are delayed */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <InboundPanel inbound={inbound} hubFilter={hubFilter} />
          <IdleReasonsChart data={reasons} />
        </div>

        <footer className="pb-4 pt-2 text-center text-xs text-muted-foreground">
          VRL Control Tower · demo data · updates live while running
        </footer>
      </main>
    </div>
  )
}
