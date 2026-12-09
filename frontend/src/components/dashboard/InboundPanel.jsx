import { Truck } from 'lucide-react'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { fmtMins } from './status'

function etaTone(min) {
  if (min == null) return 'muted'
  if (min <= 30) return 'danger' // arriving very soon — plan a dock now
  if (min <= 90) return 'warn'
  return 'muted'
}

export function InboundPanel({ inbound, hubName }) {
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
          {hubName
            ? `Heading to ${hubName}.`
            : 'Heading to any hub. Pick a hub above to narrow it down.'}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2.5">
        {inbound.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted-foreground">
            No trucks inbound.
          </p>
        ) : (
          inbound.map((t) => (
            <div
              key={t.truck_no}
              className="flex items-center justify-between gap-3 rounded-lg border p-2.5"
            >
              <div className="min-w-0">
                <div className="font-medium tabular-nums">{t.truck_no}</div>
                <div className="text-xs text-muted-foreground">
                  {t.origin_hub_name} → {t.destination_hub_name} ·{' '}
                  {Math.round(t.load_pct ?? 0)}% full
                </div>
              </div>
              <div className="text-right">
                <Badge variant={etaTone(t.eta_minutes)}>
                  ETA {fmtMins(t.eta_minutes)}
                </Badge>
                {t.status === 'stopped' ? (
                  <div className="mt-1 text-[11px] font-medium text-danger">
                    stopped on route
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
