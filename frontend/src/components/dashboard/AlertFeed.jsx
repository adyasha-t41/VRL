import { AlertTriangle, ArrowUpRight, MessageSquare } from 'lucide-react'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { ALERT_TYPES, ownerLabel } from '@/data/labels'
import { ALERT_STATUS, fmtMins } from './status'

// What has been decided — these actions are taken by staff on the WhatsApp
// bot (ack / resolve replies). The dashboard only reflects them.
function decisionLine(a) {
  const who = ownerLabel(a.owner_role, a.hub_name)
  if (a.status === 'resolved') return `Resolved by ${who}`
  if (a.status === 'acknowledged') return `Taken by ${who}`
  return `Waiting for ${who} to respond`
}

export function AlertFeed({ alerts }) {
  // Open first, then acknowledged, then resolved; oldest-open on top.
  const order = { open: 0, acknowledged: 1, resolved: 2 }
  const sorted = alerts
    .slice()
    .sort(
      (a, b) =>
        order[a.status] - order[b.status] || b.age_minutes - a.age_minutes,
    )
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
        {sorted.map((a) => {
          const type = ALERT_TYPES[a.type] ?? { label: a.type, hint: '' }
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
                    <span className="font-medium">{type.label}</span>
                    {a.is_escalated ? (
                      <Badge variant="danger" className="gap-1">
                        <ArrowUpRight className="size-3" /> Escalated
                      </Badge>
                    ) : null}
                  </div>
                  <div className="mt-0.5 text-sm text-muted-foreground">
                    <span className="font-medium tabular-nums text-foreground">
                      {a.truck_no}
                    </span>{' '}
                    · {a.hub_name ?? 'On route'}
                    {type.hint ? ` · ${type.hint}` : ''}
                  </div>
                </div>
                <Badge variant={ALERT_STATUS[a.status].variant}>
                  {ALERT_STATUS[a.status].label}
                </Badge>
              </div>

              <div className="mt-2.5 flex items-center justify-between gap-2 text-xs text-muted-foreground">
                <span className="flex items-center gap-1.5">
                  <MessageSquare className="size-3.5 shrink-0" />
                  <span className="text-foreground">{decisionLine(a)}</span>
                </span>
                <span className="shrink-0">{fmtMins(a.age_minutes)} old</span>
              </div>
            </div>
          )
        })}
      </CardContent>
    </Card>
  )
}
