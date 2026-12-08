import { PackageCheck, Truck } from 'lucide-react'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { HUB_BY_ID } from '@/data/fleet'
import { dockPlan } from '@/store/useDashboard'
import { fmtMins } from './status'

function etaTone(min) {
  if (min <= 30) return 'danger' // arriving very soon — plan a dock now
  if (min <= 90) return 'warn'
  return 'muted'
}

export function InboundPanel({ inbound, hubFilter }) {
  const hub = hubFilter === 'all' ? null : HUB_BY_ID[hubFilter]
  const plan = hub ? dockPlan(hub.id) : null

  return (
    <Card className="h-full">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Truck className="size-4 text-muted-foreground" />
          Inbound trucks
          <Badge variant="muted" className="ml-1">
            {inbound.length}
          </Badge>
        </CardTitle>
        <CardDescription>
          {hub
            ? `Heading to ${hub.name} — plan docks and loaders.`
            : 'Heading to any hub. Pick a hub above to plan its docks.'}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2.5">
        {plan ? (
          <div className="flex items-center gap-2 rounded-md bg-muted/60 px-3 py-2 text-xs text-muted-foreground">
            <PackageCheck className="size-3.5" />
            {plan.docksFree} docks free · {plan.loadersOnShift} loaders on shift
          </div>
        ) : null}

        {inbound.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted-foreground">
            No trucks inbound.
          </p>
        ) : (
          inbound.map((t) => (
            <div
              key={t.id}
              className="flex items-center justify-between gap-3 rounded-lg border p-2.5"
            >
              <div className="min-w-0">
                <div className="font-medium tabular-nums">{t.plate}</div>
                <div className="text-xs text-muted-foreground">
                  {HUB_BY_ID[t.from]?.name} → {HUB_BY_ID[t.to]?.name} ·{' '}
                  {t.loadPct}% full
                </div>
              </div>
              <div className="text-right">
                <Badge variant={etaTone(t.etaMin)}>
                  ETA {fmtMins(t.etaMin)}
                </Badge>
                {t.status === 'alert' ? (
                  <div className="mt-1 text-[11px] font-medium text-danger">
                    delayed
                  </div>
                ) : null}
              </div>
            </div>
          ))
        )}
      </CardContent>
    </Card>
  )
}
