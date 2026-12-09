// Plain-language labels for the values the backend sends. No data lives here:
// trucks, alerts, hubs and KPIs all come from the API (see src/lib/api.js).

// Same keys, same order as the backend's DelayReason enum.
export const DELAY_REASONS = [
  { key: 'waiting_load', label: 'Waiting for load' },
  { key: 'no_driver', label: 'No driver' },
  { key: 'docks_full', label: 'Docks full' },
  { key: 'leaving_now', label: 'Leaving now' },
  { key: 'ready', label: 'Ready' },
  { key: 'no_reply', label: 'No reply' },
]
const REASON_LABEL = Object.fromEntries(
  DELAY_REASONS.map((r) => [r.key, r.label]),
)
export const reasonLabel = (k) => REASON_LABEL[k] ?? '—'

const OWNER_LABEL = {
  hub_manager: 'Hub mgr',
  fleet_manager: 'Fleet mgr',
  director: 'Director',
}

/** Who an alert or truck sits with, e.g. "Hub mgr · Pune" or "Fleet mgr". */
export function ownerLabel(role, hubName) {
  const label = OWNER_LABEL[role]
  if (!label) return '—'
  return role === 'hub_manager' && hubName ? `${label} · ${hubName}` : label
}

// Same keys as the backend's AlertType enum.
export const ALERT_TYPES = {
  held_at_hub: { label: 'Held at hub', hint: 'Parked longer than planned' },
  departure_delayed: {
    label: 'Departure delayed',
    hint: 'Past planned departure time',
  },
  ready_not_dispatched: {
    label: 'Ready, not dispatched',
    hint: 'Loaded and waiting to leave',
  },
  stopped_on_route: {
    label: 'Stopped on route',
    hint: 'Not moving, outside any hub',
  },
  gps_offline: { label: 'GPS offline', hint: 'No GPS signal during a trip' },
}
