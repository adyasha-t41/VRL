import { useEffect, useMemo, useState } from 'react'
import { TopBar } from '@/components/dashboard/TopBar'
import { KpiCards } from '@/components/dashboard/KpiCards'
import { IdleTrucksTable } from '@/components/dashboard/IdleTrucksTable'
import { AlertFeed } from '@/components/dashboard/AlertFeed'
import { InboundPanel } from '@/components/dashboard/InboundPanel'
import { IdleReasonsChart } from '@/components/dashboard/IdleReasonsChart'
import { MessagesPanel } from '@/components/dashboard/MessagesPanel'
import {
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
  const [hubFilter, setHubFilter] = useState('all')
  const [dark, toggleDark] = useDarkMode()
  const {
    hubs,
    trucks,
    alerts,
    kpis,
    sim,
    messages,
    whatsappMode,
    clock,
    error,
    setSpeed,
    resetDemo,
    sendReply,
  } = useDashboard(hubFilter)

  const hubName = hubs.find((h) => String(h.id) === hubFilter)?.name ?? null
  const idleRows = useMemo(() => idleTrucks(trucks), [trucks])
  const inbound = useMemo(
    () => inboundTrucks(trucks, hubName),
    [trucks, hubName],
  )
  const reasons = useMemo(() => idleReasonCounts(kpis), [kpis])

  return (
    <div className="min-h-screen bg-background">
      <TopBar
        hubs={hubs}
        hubFilter={hubFilter}
        onHubChange={setHubFilter}
        sim={sim}
        offline={!!error}
        clock={clock}
        onSpeedChange={setSpeed}
        onReset={resetDemo}
        dark={dark}
        onToggleDark={toggleDark}
      />

      <main className="mx-auto max-w-[1500px] space-y-5 px-4 py-5 sm:px-6 sm:py-6">
        {error ? (
          <div
            role="alert"
            className="rounded-lg border border-danger/40 bg-danger/10 px-4 py-3 text-sm text-danger"
          >
            {error}. Showing the last data received; retrying every few seconds.
          </div>
        ) : null}

        {/* KPI row */}
        <KpiCards kpis={kpis} />

        {/* Idle trucks + alert feed — scroll within a fixed height */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
          <div className="h-[520px] lg:col-span-2">
            <IdleTrucksTable rows={idleRows} />
          </div>
          <div className="h-[520px] lg:col-span-1">
            <AlertFeed alerts={alerts} />
          </div>
        </div>

        {/* Inbound + why trucks are delayed */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <InboundPanel inbound={inbound} hubName={hubName} />
          <IdleReasonsChart data={reasons} />
        </div>

        {/* WhatsApp log (+ mock reply box in mock mode) */}
        <MessagesPanel
          messages={messages}
          whatsappMode={whatsappMode}
          onSend={sendReply}
        />

        <footer className="pb-4 pt-2 text-center text-xs text-muted-foreground">
          VRL Control Tower · data from the backend · refreshes every few
          seconds
        </footer>
      </main>
    </div>
  )
}
