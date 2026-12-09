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
import { ownerLabel, reasonLabel } from '@/data/labels'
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
                const hours = (t.minutes_at_hub ?? 0) / 60
                const severe = hours >= 5
                return (
                  <TableRow key={t.truck_no}>
                    <TableCell className="pl-5 font-medium tabular-nums">
                      {t.truck_no}
                    </TableCell>
                    <TableCell>{t.hub_name}</TableCell>
                    <TableCell>
                      <span
                        className={
                          severe
                            ? 'font-semibold text-danger tabular-nums'
                            : 'tabular-nums'
                        }
                      >
                        {fmtHours(hours)}
                      </span>
                    </TableCell>
                    <TableCell>
                      <LoadBar pct={Math.round(t.load_pct ?? 0)} />
                    </TableCell>
                    <TableCell>
                      <Badge variant="outline">
                        {reasonLabel(t.delay_reason)}
                      </Badge>
                    </TableCell>
                    <TableCell className="pr-5 text-sm text-muted-foreground">
                      {ownerLabel(t.owner_role, t.hub_name)}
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
