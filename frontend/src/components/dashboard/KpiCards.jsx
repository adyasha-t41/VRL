import { BellRing, Clock3, ParkingSquare, TrendingUp } from 'lucide-react'
import { Card, CardContent } from '@/components/ui/card'
import { cn } from '@/lib/utils'

function Kpi({ icon: Icon, label, value, unit, sub, tone = 'default', title }) {
  const toneRing = {
    default: 'bg-muted text-foreground',
    ok: 'bg-ok/15 text-ok',
    warn: 'bg-warn/15 text-warn',
    danger: 'bg-danger/15 text-danger',
    info: 'bg-info/15 text-info',
  }[tone]

  return (
    <Card title={title}>
      <CardContent className="flex items-start gap-4 p-4 sm:p-5">
        <div
          className={cn(
            'grid size-11 shrink-0 place-items-center rounded-lg',
            toneRing,
          )}
        >
          <Icon className="size-5" />
        </div>
        <div className="min-w-0">
          <div className="text-sm text-muted-foreground">{label}</div>
          <div className="mt-0.5 flex items-baseline gap-1">
            <span className="text-3xl font-semibold tabular-nums tracking-tight">
              {value}
            </span>
            {unit && value !== '—' ? (
              <span className="text-sm font-medium text-muted-foreground">
                {unit}
              </span>
            ) : null}
          </div>
          {sub ? (
            <div className="mt-1 text-xs text-muted-foreground">{sub}</div>
          ) : null}
        </div>
      </CardContent>
    </Card>
  )
}

/** The four headline numbers, straight from GET /kpis (null until it loads). */
export function KpiCards({ kpis }) {
  const k = kpis ?? {}
  const avgHours =
    k.avg_minutes_at_hub == null ? null : k.avg_minutes_at_hub / 60
  const onTime = k.on_time_departure_pct

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Kpi
        icon={ParkingSquare}
        label="Idle trucks now"
        value={k.idle_trucks ?? '—'}
        tone={k.idle_trucks > 3 ? 'warn' : 'default'}
        sub={`${k.at_hub ?? '—'} trucks currently at hubs`}
        title="Trucks parked at a hub longer than planned"
      />
      <Kpi
        icon={Clock3}
        label="Avg hours at hub"
        value={avgHours == null ? '—' : avgHours.toFixed(1)}
        unit="h"
        tone={avgHours > 4 ? 'warn' : 'default'}
        sub="Across all trucks at hubs"
        title="Average time trucks have been sitting at hubs"
      />
      <Kpi
        icon={TrendingUp}
        label="On-time departures"
        value={onTime ?? '—'}
        unit="%"
        tone={
          onTime == null
            ? 'default'
            : onTime >= 80
              ? 'ok'
              : onTime >= 60
                ? 'warn'
                : 'danger'
        }
        sub="Trucks that left on schedule"
        title="Share of departed trucks that left on time"
      />
      <Kpi
        icon={BellRing}
        label="Open alerts"
        value={k.open_alerts ?? '—'}
        tone={k.open_alerts > 0 ? 'danger' : 'ok'}
        sub={
          k.acknowledged_alerts
            ? `${k.acknowledged_alerts} acknowledged, being worked`
            : 'Nothing acknowledged yet'
        }
        title="Alerts not yet resolved"
      />
    </div>
  )
}
