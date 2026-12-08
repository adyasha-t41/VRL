// Builds the same dashboard view-model as the live path, but from the local
// mock simulation — so the dashboard still demos when the backend is down.
import {
  ALERT_TYPES,
  DOCK_PLAN,
  HUBS,
  HUB_BY_ID,
  owners,
  reasonLabel,
} from './fleet'
import {
  computeKpis,
  idleReasonCounts,
  idleTrucks,
  inboundTrucks,
} from '@/store/useDashboard'

function ownerLabelFor(a) {
  return a.ownerLevel === 'fleet' ? owners.fleet : owners.hub(a.hub)
}

export function buildMockViewModel({ trucks, alerts }, hubFilter) {
  const selected = hubFilter === 'all' ? null : hubFilter
  const hubTrucks = selected
    ? trucks.filter(
        (t) => t.hub === selected || t.from === selected || t.to === selected,
      )
    : trucks
  const hubAlerts = selected ? alerts.filter((a) => a.hub === selected) : alerts

  const idleRows = idleTrucks(selected ? hubTrucks : trucks).map((t) => ({
    id: t.id,
    plate: t.plate,
    hubName: HUB_BY_ID[t.hub]?.name,
    idleHours: t.idleHours ?? 0,
    loadPct: t.loadPct ?? 0,
    reasonLabel: reasonLabel(t.reason),
    ownerLabel: owners.hub(t.hub),
  }))

  const inbound = inboundTrucks(trucks, selected || 'all').map((t) => ({
    id: t.id,
    plate: t.plate,
    originName: HUB_BY_ID[t.from]?.name,
    destName: HUB_BY_ID[t.to]?.name,
    loadPct: t.loadPct ?? 0,
    etaMin: t.etaMin,
    delayed: t.status === 'alert',
  }))

  const alertRows = hubAlerts.map((a) => {
    const meta = ALERT_TYPES[a.type] ?? { label: a.type, hint: '' }
    return {
      id: a.id,
      typeKey: a.type,
      typeLabel: meta.label,
      typeHint: meta.hint,
      plate: a.plate,
      hubName: HUB_BY_ID[a.hub]?.name,
      ownerLabel: ownerLabelFor(a),
      status: a.status,
      ageMin: a.ageMin,
      escalated: a.escalated,
    }
  })

  return {
    hubs: HUBS.map((h) => ({ id: h.id, name: h.name, hq: h.hq })),
    kpis: computeKpis(hubTrucks, hubAlerts),
    idleRows,
    inbound,
    alerts: alertRows,
    reasons: idleReasonCounts(selected ? hubTrucks : trucks),
    selectedHubName: selected ? HUB_BY_ID[selected]?.name : null,
    plan: selected ? DOCK_PLAN[selected] : null,
  }
}
