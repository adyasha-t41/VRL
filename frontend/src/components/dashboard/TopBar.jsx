import { Clock, Moon, Radio, Sun, Truck, WifiOff } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Segmented } from '@/components/ui/segmented'
import { Select } from '@/components/ui/select'
import { Separator } from '@/components/ui/separator'

const SPEED_OPTIONS = [
  { label: 'Pause', value: 'paused' },
  { label: '1×', value: '1x' },
  { label: '4×', value: '4x' },
]

export function TopBar({
  hubs,
  hubFilter,
  onHubChange,
  speed,
  onSpeedChange,
  now,
  dark,
  onToggleDark,
  source,
  apiBase,
}) {
  const isLive = source === 'live'
  return (
    <header className="sticky top-0 z-30 border-b bg-background/85 backdrop-blur supports-[backdrop-filter]:bg-background/70">
      <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-5 gap-y-3 px-4 py-3 sm:px-6">
        {/* Brand */}
        <div className="flex items-center gap-2.5">
          <div className="grid size-9 place-items-center rounded-lg bg-primary text-primary-foreground">
            <Truck className="size-5" />
          </div>
          <div className="leading-tight">
            <div className="text-[15px] font-semibold">VRL Control Tower</div>
            <div className="text-xs text-muted-foreground">
              Live fleet &amp; hub operations
            </div>
          </div>
        </div>

        <Separator orientation="vertical" className="hidden h-9 sm:block" />

        {/* Hub filter */}
        <label className="flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">Hub</span>
          <Select
            value={hubFilter}
            onChange={(e) => onHubChange(e.target.value)}
            className="w-40"
            aria-label="Filter by hub"
          >
            <option value="all">All hubs</option>
            {hubs.map((h) => (
              <option key={h.id} value={String(h.id)}>
                {h.name}
                {h.hq ? ' (HQ)' : ''}
              </option>
            ))}
          </Select>
        </label>

        {/* Right cluster */}
        <div className="ml-auto flex flex-wrap items-center gap-x-4 gap-y-2">
          <Badge
            variant={isLive ? 'ok' : 'warn'}
            className="gap-1.5"
            title={
              isLive
                ? `Connected to backend (${apiBase})`
                : 'Backend unreachable — showing demo data'
            }
          >
            {isLive ? (
              <Radio className="size-3 animate-pulse-dot" />
            ) : (
              <WifiOff className="size-3" />
            )}
            {isLive ? 'Live API' : 'Demo data'}
          </Badge>

          <div className="flex items-center gap-2 tabular-nums">
            <Clock className="size-4 text-muted-foreground" />
            <span className="text-sm font-medium">
              {now.toLocaleTimeString([], {
                hour: '2-digit',
                minute: '2-digit',
                second: '2-digit',
              })}
            </span>
          </div>

          {/* Demo speed only steers the offline simulation */}
          {!isLive ? (
            <label className="flex items-center gap-2 text-sm">
              <span className="hidden text-muted-foreground sm:inline">
                Demo speed
              </span>
              <Segmented
                size="sm"
                options={SPEED_OPTIONS}
                value={speed}
                onChange={onSpeedChange}
              />
            </label>
          ) : null}

          <Button
            variant="outline"
            size="icon"
            onClick={onToggleDark}
            aria-label="Toggle dark mode"
            title="Toggle dark mode"
          >
            {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
          </Button>
        </div>
      </div>
    </header>
  )
}
