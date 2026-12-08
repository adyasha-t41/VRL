import { useState } from 'react'
import { MapPin } from 'lucide-react'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { HUBS, HUB_BY_ID } from '@/data/fleet'
import { dotKind, truckPosition } from '@/store/useDashboard'
import { TRUCK_STATUS, fmtMins } from './status'

const DOT_COLOR = {
  moving: 'hsl(var(--ok))',
  idle: 'hsl(var(--warn))',
  alert: 'hsl(var(--danger))',
}

const LEGEND = [
  { kind: 'moving', label: 'On the move' },
  { kind: 'idle', label: 'Idle / at dock' },
  { kind: 'alert', label: 'Needs attention' },
]

export function LiveMap({ trucks, hubFilter }) {
  const [selected, setSelected] = useState(null)
  const sel = trucks.find((t) => t.id === selected) || null

  // Dim trucks not related to the filtered hub (origin or destination or parked).
  const isFocused = (t) =>
    hubFilter === 'all' ||
    t.hub === hubFilter ||
    t.from === hubFilter ||
    t.to === hubFilter

  return (
    <Card className="h-full">
      <CardHeader className="flex-row items-center justify-between gap-3 space-y-0">
        <div>
          <CardTitle className="flex items-center gap-2">
            <MapPin className="size-4 text-muted-foreground" /> Live map
          </CardTitle>
          <CardDescription>
            Hubs show their 500 m geofence zone. Tap a truck for details.
          </CardDescription>
        </div>
        <div className="hidden flex-wrap items-center gap-3 sm:flex">
          {LEGEND.map((l) => (
            <span
              key={l.kind}
              className="flex items-center gap-1.5 text-xs text-muted-foreground"
            >
              <span
                className="inline-block size-2.5 rounded-full"
                style={{ background: DOT_COLOR[l.kind] }}
              />
              {l.label}
            </span>
          ))}
        </div>
      </CardHeader>
      <CardContent>
        <div className="relative overflow-hidden rounded-lg border bg-[radial-gradient(hsl(var(--border))_1px,transparent_1px)] [background-size:22px_22px]">
          <svg
            viewBox="0 0 100 80"
            className="h-[360px] w-full sm:h-[440px]"
            role="img"
            aria-label="Map of hubs and active trucks"
          >
            {/* Routes between hubs that currently have a truck on them */}
            {trucks
              .filter(
                (t) =>
                  t.from &&
                  t.to &&
                  (t.status === 'moving' || t.status === 'alert'),
              )
              .map((t) => {
                const a = HUB_BY_ID[t.from]
                const b = HUB_BY_ID[t.to]
                return (
                  <line
                    key={`r-${t.id}`}
                    x1={a.x}
                    y1={a.y}
                    x2={b.x}
                    y2={b.y}
                    stroke="hsl(var(--border))"
                    strokeWidth="0.5"
                    strokeDasharray="1.5 1.5"
                    opacity={isFocused(t) ? 0.9 : 0.25}
                  />
                )
              })}

            {/* Hubs with geofence circles */}
            {HUBS.map((h) => {
              const active = hubFilter === 'all' || hubFilter === h.id
              return (
                <g key={h.id} opacity={active ? 1 : 0.4}>
                  <circle
                    cx={h.x}
                    cy={h.y}
                    r={h.r}
                    fill="hsl(var(--info))"
                    fillOpacity="0.08"
                    stroke="hsl(var(--info))"
                    strokeOpacity="0.5"
                    strokeWidth="0.4"
                    strokeDasharray="1 1"
                  />
                  <circle cx={h.x} cy={h.y} r="1.1" fill="hsl(var(--info))" />
                  <text
                    x={h.x}
                    y={h.y - h.r - 1.2}
                    textAnchor="middle"
                    className="fill-foreground"
                    style={{ fontSize: 2.6, fontWeight: 600 }}
                  >
                    {h.name}
                    {h.hq ? ' ★' : ''}
                  </text>
                </g>
              )
            })}

            {/* Trucks */}
            {trucks.map((t) => {
              const p = truckPosition(t)
              const kind = dotKind(t)
              const focused = isFocused(t)
              const isSel = t.id === selected
              return (
                <g
                  key={t.id}
                  transform={`translate(${p.x} ${p.y})`}
                  opacity={focused ? 1 : 0.3}
                  style={{ cursor: 'pointer' }}
                  onClick={() => setSelected(isSel ? null : t.id)}
                >
                  <title>{`${t.plate} — ${TRUCK_STATUS[t.status].label}`}</title>
                  {isSel ? (
                    <circle
                      r="3.4"
                      fill="none"
                      stroke={DOT_COLOR[kind]}
                      strokeWidth="0.5"
                    />
                  ) : null}
                  {kind === 'alert' ? (
                    <circle r="3" fill={DOT_COLOR[kind]} opacity="0.25">
                      <animate
                        attributeName="r"
                        values="2;3.6;2"
                        dur="1.6s"
                        repeatCount="indefinite"
                      />
                    </circle>
                  ) : null}
                  <circle
                    r="1.7"
                    fill={DOT_COLOR[kind]}
                    stroke="hsl(var(--card))"
                    strokeWidth="0.5"
                  />
                </g>
              )
            })}
          </svg>

          {/* Selected truck detail */}
          {sel ? (
            <div className="absolute bottom-3 left-3 right-3 rounded-md border bg-card/95 p-3 shadow-md backdrop-blur sm:right-auto sm:max-w-sm">
              <div className="flex items-center justify-between gap-3">
                <span className="font-semibold tabular-nums">{sel.plate}</span>
                <Badge variant={TRUCK_STATUS[sel.status].variant}>
                  {TRUCK_STATUS[sel.status].label}
                </Badge>
              </div>
              <div className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-muted-foreground">
                <span>
                  Driver: <span className="text-foreground">{sel.driver}</span>
                </span>
                <span>
                  Load: <span className="text-foreground">{sel.loadPct}%</span>
                </span>
                {sel.to ? (
                  <>
                    <span>
                      To:{' '}
                      <span className="text-foreground">
                        {HUB_BY_ID[sel.to]?.name}
                      </span>
                    </span>
                    <span>
                      ETA:{' '}
                      <span className="text-foreground">
                        {fmtMins(sel.etaMin)}
                      </span>
                    </span>
                  </>
                ) : (
                  <span>
                    At:{' '}
                    <span className="text-foreground">
                      {HUB_BY_ID[sel.hub]?.name}
                    </span>
                  </span>
                )}
              </div>
            </div>
          ) : null}
        </div>
      </CardContent>
    </Card>
  )
}
