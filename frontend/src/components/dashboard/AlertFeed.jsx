import { AlertTriangle, ArrowUpRight, MessageSquare } from 'lucide-react'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { ALERT_STATUS, fmtMins } from './status'

// What has been decided — ack/resolve happen on WhatsApp; the dashboard only
// reflects the current owner and status.
function decisionLine(a) {
  if (a.status === 'resolved') return `Resolved by ${a.ownerLabel}`
  if (a.status === 'acknowledged') return `Taken by ${a.ownerLabel}`
  return `Waiting for ${a.ownerLabel} to respond`
}

export function AlertFeed({ alerts }) {
  // Open first, then acknowledged, then resolved; oldest-open on top.
  const order = { open: 0, acknowledged: 1, resolved: 2 }
  const sorted = alerts
    .slice()
    .sort((a, b) => order[a.status] - order[b.status] || b.ageMin - a.ageMin)
  const openCount = alerts.filter((a) => a.status === 'open').length

  return (
    <Card className="flex h-full flex-col">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <AlertTriangle className="size-4 text-muted-foreground" />
          Alert feed
          {openCount > 0 ? (
            <Badge variant="danger" className="ml-1">
              {openCount} open
            </Badge>
          ) : null}
        </CardTitle>
        <CardDescription>
          Owner and status update live as staff reply on WhatsApp.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex-1 space-y-2.5 overflow-y-auto scroll-thin px-4 pb-4 sm:px-5 sm:pb-5">
        {sorted.length === 0 ? (
          <p className="py-8 text-center text-sm text-muted-foreground">
            No alerts. All clear.
          </p>
        ) : null}
        {sorted.map((a) => {
          const resolved = a.status === 'resolved'
          return (
            <div
              key={a.id}
              className={`rounded-lg border p-3 transition-colors ${
                resolved ? 'opacity-60' : ''
              } ${a.status === 'open' ? 'border-danger/40 bg-danger/[0.03]' : ''}`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-medium">{a.typeLabel}</span>
                    {a.escalated ? (
                      <Badge variant="danger" className="gap-1">
                        <ArrowUpRight className="size-3" /> Escalated
                      </Badge>
                    ) : null}
                  </div>
                  <div className="mt-0.5 text-sm text-muted-foreground">
                    <span className="font-medium tabular-nums text-foreground">
                      {a.plate}
                    </span>{' '}
                    · {a.hubName ?? '—'} · {a.typeHint}
                  </div>
                </div>
                <Badge variant={ALERT_STATUS[a.status]?.variant}>
                  {ALERT_STATUS[a.status]?.label ?? a.status}
                </Badge>
              </div>

              <div className="mt-2.5 flex items-center justify-between gap-2 text-xs text-muted-foreground">
                <span className="flex items-center gap-1.5">
                  <MessageSquare className="size-3.5 shrink-0" />
                  <span className="text-foreground">{decisionLine(a)}</span>
                </span>
                <span className="shrink-0">{fmtMins(a.ageMin)} old</span>
              </div>
            </div>
          )
        })}
      </CardContent>
    </Card>
  )
}
