import { BarChart3 } from 'lucide-react'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'

export function IdleReasonsChart({ data }) {
  const total = data.reduce((s, d) => s + d.count, 0)
  const max = Math.max(1, ...data.map((d) => d.count))

  return (
    <Card className="h-full">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <BarChart3 className="size-4 text-muted-foreground" />
          Why trucks are idle
        </CardTitle>
        <CardDescription>
          {total === 0
            ? 'No idle trucks right now.'
            : `${total} idle trucks, grouped by reason.`}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {data.map((d) => (
          <div key={d.key}>
            <div className="mb-1 flex items-center justify-between text-sm">
              <span className="text-muted-foreground">{d.label}</span>
              <span className="font-medium tabular-nums">{d.count}</span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted">
              <div
                className="h-full rounded-full bg-info transition-all duration-500"
                style={{ width: `${(d.count / max) * 100}%` }}
              />
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
  )
}
