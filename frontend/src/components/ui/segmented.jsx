import { cn } from '@/lib/utils'

/**
 * Segmented control: a compact row of mutually-exclusive options.
 * options: [{ label, value, icon? }]
 */
export function Segmented({
  options,
  value,
  onChange,
  className,
  size = 'default',
}) {
  const pad = size === 'sm' ? 'h-7 px-2 text-xs' : 'h-8 px-3 text-sm'
  return (
    <div
      role="tablist"
      className={cn(
        'inline-flex items-center gap-1 rounded-md border bg-muted/60 p-0.5',
        className,
      )}
    >
      {options.map((opt) => {
        const active = opt.value === value
        const Icon = opt.icon
        return (
          <button
            key={opt.value}
            role="tab"
            aria-selected={active}
            type="button"
            onClick={() => onChange(opt.value)}
            className={cn(
              'inline-flex items-center justify-center gap-1.5 rounded font-medium transition-colors',
              pad,
              active
                ? 'bg-background text-foreground shadow-sm'
                : 'text-muted-foreground hover:text-foreground',
            )}
          >
            {Icon ? <Icon className="size-3.5" /> : null}
            {opt.label}
          </button>
        )
      })}
    </div>
  )
}
