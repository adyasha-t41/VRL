// Shared, plain-language status mappings so every panel speaks the same way.

export const ALERT_STATUS = {
  open: { label: 'Open', variant: 'danger' },
  acknowledged: { label: 'Acknowledged', variant: 'warn' },
  resolved: { label: 'Resolved', variant: 'ok' },
}

/** Human "2h 15m" style from minutes. */
export function fmtMins(mins) {
  if (mins == null) return '—'
  const m = Math.round(mins)
  if (m < 60) return `${m}m`
  const h = Math.floor(m / 60)
  const r = m % 60
  return r ? `${h}h ${r}m` : `${h}h`
}

/** Human hours like "6.4 h". */
export function fmtHours(h) {
  if (h == null) return '—'
  return `${h.toFixed(1)} h`
}
