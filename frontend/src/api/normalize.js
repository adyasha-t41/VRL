// Maps backend response shapes into the single view-model the dashboard
// components render. The mock path (data/viewModel.js) produces the same
// shape, so components never branch on the data source.

// --- label maps (backend enums -> human text) ------------------------------
export const DELAY_REASON_LABEL = {
  waiting_load: 'Waiting for load',
  no_driver: 'No driver',
  docks_full: 'Docks full',
  leaving_now: 'Leaving now',
  ready: 'Ready',
  no_reply: 'No reply',
  repair: 'Repair',
}
export const reasonLabel = (k) => DELAY_REASON_LABEL[k] ?? (k ? String(k) : '—')

export const ALERT_TYPE_META = {
  held_at_hub: { label: 'Held at hub', hint: 'Parked longer than planned' },
  departure_delayed: {
    label: 'Departure delayed',
    hint: 'Past planned departure time',
  },
  missed_departure: {
    label: 'Missed departure',
    hint: 'Past planned departure time',
  },
  stopped_on_route: {
    label: 'Stopped on route',
    hint: 'Not moving, outside any hub',
  },
  ready_not_dispatched: {
    label: 'Ready, not dispatched',
    hint: 'Loaded and ready but still at the hub',
  },
  gps_offline: { label: 'GPS offline', hint: 'No GPS signal during a trip' },
}
const alertTypeMeta = (t) =>
  ALERT_TYPE_META[t] ?? { label: t ?? 'Alert', hint: '' }

export function ownerLabel(ownerRole, hubName) {
  switch (ownerRole) {
    case 'hub_manager':
      return hubName ? `Hub mgr · ${hubName}` : 'Hub mgr'
    case 'fleet_manager':
      return 'Fleet mgr'
    case 'director':
      return 'Director'
    default:
      return '—'
  }
}

// backend TruckStatus -> dashboard "kind"
export function truckKind(t) {
  switch (t.status) {
    case 'at_hub':
      return t.is_idle ? 'idle' : 'dock'
    case 'in_workshop':
      return 'maintenance'
    case 'stopped':
      return 'alert'
    case 'in_transit':
    default:
      return 'moving'
  }
}

const roundPct = (v) => (v == null ? 0 : Math.round(v))
const minToHours = (m) => (m == null ? 0 : m / 60)

// --- the view-model builder -------------------------------------------------
export function buildLiveViewModel({ hubs, trucks, kpis, alerts }, hubFilter) {
  const hubList = (hubs || []).map((h) => ({
    id: h.id,
    name: h.name,
    hq: h.name === 'Hubballi',
  }))
  const selected =
    hubFilter === 'all'
      ? null
      : hubList.find((h) => String(h.id) === String(hubFilter)) || null
  const selectedHubId = selected?.id ?? null
  const selectedHubName = selected?.name ?? null

  const withKind = (trucks || []).map((t) => ({ ...t, _kind: truckKind(t) }))

  // Idle trucks — optionally scoped to the hub, longest-idle first.
  const idleRows = withKind
    .filter((t) => t._kind === 'idle')
    .filter((t) => selectedHubId == null || t.hub_id === selectedHubId)
    .map((t) => ({
      id: t.truck_no,
      plate: t.truck_no,
      hubName: t.hub_name,
      idleHours: minToHours(t.minutes_at_hub),
      loadPct: roundPct(t.load_pct),
      reasonLabel: reasonLabel(t.delay_reason),
      ownerLabel: ownerLabel(t.owner_role, t.hub_name),
    }))
    .sort((a, b) => b.idleHours - a.idleHours)

  // Inbound — moving/alert trucks heading to the selected hub, soonest ETA first.
  const inbound = withKind
    .filter((t) => t._kind === 'moving' || t._kind === 'alert')
    .filter(
      (t) =>
        selectedHubName == null || t.destination_hub_name === selectedHubName,
    )
    .map((t) => ({
      id: t.truck_no,
      plate: t.truck_no,
      originName: t.origin_hub_name,
      destName: t.destination_hub_name,
      loadPct: roundPct(t.load_pct),
      etaMin: t.eta_minutes,
      delayed: t._kind === 'alert',
    }))
    .sort((a, b) => (a.etaMin ?? 1e9) - (b.etaMin ?? 1e9))

  const alertRows = (alerts || []).map((a) => {
    const meta = alertTypeMeta(a.type)
    return {
      id: a.id,
      typeKey: a.type,
      typeLabel: meta.label,
      typeHint: meta.hint,
      plate: a.truck_no,
      hubName: a.hub_name,
      ownerLabel: ownerLabel(a.owner_role, a.hub_name),
      status: a.status,
      ageMin: a.age_minutes,
      escalated: a.is_escalated,
    }
  })

  const reasonCounts = kpis?.delay_reason_counts || {}
  const reasons = Object.entries(reasonCounts)
    .map(([key, count]) => ({ key, label: reasonLabel(key), count }))
    .sort((a, b) => b.count - a.count)

  const kpiVM = {
    idleNow: kpis?.idle_trucks ?? 0,
    atHubCount: kpis?.at_hub ?? 0,
    avgHours: minToHours(kpis?.avg_minutes_at_hub),
    onTimePct: kpis?.on_time_departure_pct ?? 100,
    // "Open" = not yet resolved (open + acknowledged), matching the KPI card.
    openAlerts: (kpis?.open_alerts ?? 0) + (kpis?.acknowledged_alerts ?? 0),
    acknowledged: kpis?.acknowledged_alerts ?? 0,
  }

  return {
    hubs: hubList,
    kpis: kpiVM,
    idleRows,
    inbound,
    alerts: alertRows,
    reasons,
    selectedHubName,
    plan: null, // dock/loader plan is not in the backend
  }
}
