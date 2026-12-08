import { ChevronDown } from 'lucide-react'
import { cn } from '@/lib/utils'

/**
 * Lightweight styled wrapper around a native <select>.
 * Native select keeps keyboard + mobile behaviour that non-technical
 * users already know, while matching the shadcn visual language.
 */
export function Select({ className, children, ...props }) {
  return (
    <div className="relative inline-flex">
      <select
        className={cn(
          'h-9 w-full appearance-none rounded-md border border-input bg-background pl-3 pr-9 text-sm font-medium',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background',
          'disabled:cursor-not-allowed disabled:opacity-50',
          className,
        )}
        {...props}
      >
        {children}
      </select>
      <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
    </div>
  )
}
