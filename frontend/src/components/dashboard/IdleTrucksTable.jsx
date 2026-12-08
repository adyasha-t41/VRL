import { ParkingSquare } from 'lucide-react'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { HUB_BY_ID, reasonLabel } from '@/data/fleet'
import { owners } from '@/data/fleet'
import { fmtHours } from './status'

function LoadBar({ pct }) {
  const tone = pct >= 80 ? 'bg-ok' : pct >= 40 ? 'bg-warn' : 'bg-danger'
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-muted">
        <div className={`h-full ${tone}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="tabular-nums text-xs text-muted-foreground">{pct}%</span>
    </div>
  )
}

export function IdleTrucksTable({ rows }) {
  return (
    <Card className="flex h-full flex-col">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <ParkingSquare className="size-4 text-muted-foreground" />
          Idle trucks
          <Badge variant="muted" className="ml-1">
            {rows.length}
          </Badge>
        </CardTitle>
        <CardDescription>
          Parked too long — longest wait first. Chase these to free up trucks.
        </CardDescription>
      </CardHeader>
      <CardContent className="min-h-0 flex-1 overflow-hidden px-0 pt-0 sm:px-0">
        {rows.length === 0 ? (
          <p className="px-5 py-8 text-center text-sm text-muted-foreground">
            No idle trucks right now. 🎉
          </p>
        ) : (
          <Table wrapperClassName="h-full">
            <TableHeader className="sticky top-0 z-10 bg-card [&_th]:bg-card">
              <TableRow>
                <TableHead className="pl-5">Truck</TableHead>
                <TableHead>Hub</TableHead>
                <TableHead>Idle</TableHead>
                <TableHead>Load</TableHead>
                <TableHead>Reason</TableHead>
                <TableHead className="pr-5">Owner</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((t) => {
                const severe = (t.idleHours ?? 0) >= 5
                return (
                  <TableRow key={t.id}>
                    <TableCell className="pl-5 font-medium tabular-nums">
                      {t.plate}
                    </TableCell>
                    <TableCell>{HUB_BY_ID[t.hub]?.name}</TableCell>
                    <TableCell>
                      <span
                        className={
                          severe
                            ? 'font-semibold text-danger tabular-nums'
                            : 'tabular-nums'
                        }
                      >
                        {fmtHours(t.idleHours)}
                      </span>
                    </TableCell>
                    <TableCell>
                      <LoadBar pct={t.loadPct ?? 0} />
                    </TableCell>
                    <TableCell>
                      <Badge variant="outline">{reasonLabel(t.reason)}</Badge>
                    </TableCell>
                    <TableCell className="pr-5 text-sm text-muted-foreground">
                      {owners.hub(t.hub)}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}
