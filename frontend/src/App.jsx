import { useEffect, useState } from 'react'
import { TopBar } from '@/components/dashboard/TopBar'
import { KpiCards } from '@/components/dashboard/KpiCards'
import { IdleTrucksTable } from '@/components/dashboard/IdleTrucksTable'
import { AlertFeed } from '@/components/dashboard/AlertFeed'
import { InboundPanel } from '@/components/dashboard/InboundPanel'
import { IdleReasonsChart } from '@/components/dashboard/IdleReasonsChart'
import { useDashboardData } from '@/hooks/useDashboardData'

function useDarkMode() {
  const [dark, setDark] = useState(true)
  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark)
  }, [dark])
  return [dark, () => setDark((d) => !d)]
}

export default function App() {
  const [hubFilter, setHubFilter] = useState('all')
  const [dark, toggleDark] = useDarkMode()
  const data = useDashboardData(hubFilter)

  return (
    <div className="min-h-screen bg-background">
      <TopBar
        hubs={data.hubs}
        hubFilter={hubFilter}
        onHubChange={setHubFilter}
        speed={data.speed}
        onSpeedChange={data.setSpeed}
        now={data.now}
        dark={dark}
        onToggleDark={toggleDark}
        source={data.source}
        apiBase={data.apiBase}
      />

      {data.source === 'mock' && !data.loading ? (
        <div className="border-b border-warn/30 bg-warn/10 px-4 py-2 text-center text-xs text-warn sm:px-6">
          Backend not reachable at {data.apiBase} — showing demo data. Start the
          API and it will connect automatically.
        </div>
      ) : null}

      <main className="mx-auto max-w-[1500px] space-y-5 px-4 py-5 sm:px-6 sm:py-6">
        {/* KPI row */}
        <KpiCards kpis={data.kpis} />

        {/* Idle trucks + alert feed — scroll within a fixed height */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
          <div className="h-[520px] lg:col-span-2">
            <IdleTrucksTable rows={data.idleRows} />
          </div>
          <div className="h-[520px] lg:col-span-1">
            <AlertFeed alerts={data.alerts} />
          </div>
        </div>

        {/* Inbound + why trucks are delayed */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <InboundPanel
            inbound={data.inbound}
            hubName={data.selectedHubName}
            plan={data.plan}
          />
          <IdleReasonsChart data={data.reasons} />
        </div>

        <footer className="pb-4 pt-2 text-center text-xs text-muted-foreground">
          VRL Control Tower ·{' '}
          {data.source === 'live' ? 'live data' : 'demo data'} · refreshes every
          5s
        </footer>
      </main>
    </div>
  )
}
