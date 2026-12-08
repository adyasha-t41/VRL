// ---------------------------------------------------------------------------
// Mock fleet data for the VRL Control Tower demo.
//
// This is the single place that fakes the backend. When the real API is ready
// (GET /kpis, /trucks, /alerts, POST /alerts/{id}/ack) only this file and the
// store hook need to change — the UI reads from the derived shapes below.
// ---------------------------------------------------------------------------

// Hub positions are expressed as percentages on the stylised map canvas
// (0,0 = top-left, 100,100 = bottom-right). geofence is the 500 m zone,
// drawn as a circle; `r` is its radius in map-% (visual only).
export const HUBS = [
  { id: 'pune', name: 'Pune', x: 22, y: 12, r: 6, code: 'PNQ' },
  { id: 'belgaum', name: 'Belgaum', x: 15, y: 30, r: 5.5, code: 'BGM' },
  {
    id: 'hubballi',
    name: 'Hubballi',
    x: 24,
    y: 46,
    r: 6.5,
    code: 'HBL',
    hq: true,
  },
  { id: 'bangalore', name: 'Bangalore', x: 50, y: 74, r: 6.5, code: 'BLR' },
  { id: 'hyderabad', name: 'Hyderabad', x: 72, y: 38, r: 6, code: 'HYD' },
]

export const HUB_BY_ID = Object.fromEntries(HUBS.map((h) => [h.id, h]))

export const IDLE_REASONS = [
  { key: 'waiting_load', label: 'Waiting for load' },
  { key: 'no_driver', label: 'No driver' },
  { key: 'docks_full', label: 'Docks full' },
  { key: 'repair', label: 'Repair' },
]
const REASON_LABEL = Object.fromEntries(
  IDLE_REASONS.map((r) => [r.key, r.label]),
)
export const reasonLabel = (k) => REASON_LABEL[k] ?? '—'

// Owner is who the alert currently sits with. Escalation moves hub -> fleet.
export const owners = {
  hub: (hubId) => `Hub mgr · ${HUB_BY_ID[hubId]?.name ?? hubId}`,
  fleet: 'Fleet mgr',
}

export const ALERT_TYPES = {
  held_at_hub: { label: 'Held at hub', hint: 'Parked longer than planned' },
  missed_departure: {
    label: 'Missed departure',
    hint: 'Past planned departure time',
  },
  stopped_on_route: {
    label: 'Stopped on route',
    hint: 'Not moving, outside any hub',
  },
  gps_offline: { label: 'GPS offline', hint: 'No GPS signal during a trip' },
}

// --- Trucks ----------------------------------------------------------------
// status: 'moving' (on route, healthy) | 'idle' (parked at hub too long)
//         | 'alert' (something wrong) | 'dock' (docked, being worked) | 'maintenance'
// For moving/alert trucks, position = interpolation of from->to by `progress`.
// For hub trucks, position = that hub (+ small jitter for readability).
export const INITIAL_TRUCKS = [
  {
    id: 't1',
    plate: 'KA25 AB 1234',
    driver: 'Suresh K.',
    status: 'moving',
    from: 'hubballi',
    to: 'pune',
    progress: 0.38,
    loadPct: 86,
    speed: 58,
    etaMin: 95,
    lastPingMin: 1,
    onTime: true,
  },
  {
    id: 't2',
    plate: 'MH12 CD 5678',
    driver: 'Ganesh P.',
    status: 'moving',
    from: 'pune',
    to: 'hubballi',
    progress: 0.62,
    loadPct: 40,
    speed: 62,
    etaMin: 48,
    lastPingMin: 0,
    onTime: true,
  },
  {
    id: 't3',
    plate: 'KA20 EF 9012',
    driver: 'Imran S.',
    status: 'alert',
    alertType: 'stopped_on_route',
    from: 'hubballi',
    to: 'bangalore',
    progress: 0.55,
    loadPct: 72,
    speed: 0,
    etaMin: 140,
    lastPingMin: 2,
    onTime: false,
  },
  {
    id: 't4',
    plate: 'TS07 GH 3456',
    driver: 'Ravi T.',
    status: 'moving',
    from: 'hyderabad',
    to: 'hubballi',
    progress: 0.25,
    loadPct: 93,
    speed: 54,
    etaMin: 210,
    lastPingMin: 1,
    onTime: true,
  },
  {
    id: 't5',
    plate: 'KA01 JK 7788',
    driver: 'Mahesh N.',
    status: 'alert',
    alertType: 'gps_offline',
    from: 'bangalore',
    to: 'hyderabad',
    progress: 0.42,
    loadPct: 61,
    speed: 0,
    etaMin: 165,
    lastPingMin: 36,
    onTime: false,
  },

  {
    id: 't6',
    plate: 'KA25 LM 2211',
    driver: 'Prakash V.',
    status: 'idle',
    hub: 'hubballi',
    loadPct: 0,
    idleHours: 6.4,
    reason: 'waiting_load',
    speed: 0,
    lastPingMin: 1,
  },
  {
    id: 't7',
    plate: 'KA25 NP 4532',
    driver: 'Deepak R.',
    status: 'idle',
    hub: 'hubballi',
    loadPct: 100,
    idleHours: 4.1,
    reason: 'no_driver',
    speed: 0,
    lastPingMin: 1,
  },
  {
    id: 't8',
    plate: 'MH12 QR 1190',
    driver: '—',
    status: 'idle',
    hub: 'pune',
    loadPct: 100,
    idleHours: 5.2,
    reason: 'docks_full',
    speed: 0,
    lastPingMin: 1,
  },
  {
    id: 't9',
    plate: 'KA20 ST 8821',
    driver: 'Nitin D.',
    status: 'idle',
    hub: 'belgaum',
    loadPct: 20,
    idleHours: 3.3,
    reason: 'waiting_load',
    speed: 0,
    lastPingMin: 1,
  },
  {
    id: 't10',
    plate: 'KA01 UV 6655',
    driver: 'Vikram J.',
    status: 'idle',
    hub: 'bangalore',
    loadPct: 0,
    idleHours: 2.1,
    reason: 'repair',
    speed: 0,
    lastPingMin: 1,
  },

  {
    id: 't11',
    plate: 'KA25 WX 3377',
    driver: 'Arun M.',
    status: 'dock',
    hub: 'hubballi',
    loadPct: 55,
    idleHours: 0.6,
    speed: 0,
    lastPingMin: 1,
  },
  {
    id: 't12',
    plate: 'TS09 YZ 9988',
    driver: 'Kiran B.',
    status: 'dock',
    hub: 'hyderabad',
    loadPct: 70,
    idleHours: 0.9,
    speed: 0,
    lastPingMin: 1,
  },
  {
    id: 't13',
    plate: 'KA20 AA 1010',
    driver: '—',
    status: 'maintenance',
    hub: 'belgaum',
    loadPct: 0,
    idleHours: 0,
    speed: 0,
    lastPingMin: 1,
  },
  {
    id: 't14',
    plate: 'MH12 BB 2020',
    driver: 'Sanjay H.',
    status: 'moving',
    from: 'pune',
    to: 'belgaum',
    progress: 0.8,
    loadPct: 48,
    speed: 60,
    etaMin: 22,
    lastPingMin: 0,
    onTime: true,
  },
]

// --- Alerts ----------------------------------------------------------------
export const INITIAL_ALERTS = [
  {
    id: 'a1',
    type: 'stopped_on_route',
    plate: 'KA20 EF 9012',
    hub: 'hubballi',
    ownerLevel: 'fleet',
    status: 'open',
    ageMin: 44,
    escalated: true,
  },
  {
    id: 'a2',
    type: 'gps_offline',
    plate: 'KA01 JK 7788',
    hub: 'bangalore',
    ownerLevel: 'fleet',
    status: 'acknowledged',
    ageMin: 36,
    escalated: true,
  },
  {
    id: 'a3',
    type: 'missed_departure',
    plate: 'MH12 QR 1190',
    hub: 'pune',
    ownerLevel: 'hub',
    status: 'open',
    ageMin: 28,
    escalated: false,
  },
  {
    id: 'a4',
    type: 'held_at_hub',
    plate: 'KA25 LM 2211',
    hub: 'hubballi',
    ownerLevel: 'hub',
    status: 'open',
    ageMin: 72,
    escalated: false,
  },
  {
    id: 'a5',
    type: 'held_at_hub',
    plate: 'KA25 NP 4532',
    hub: 'hubballi',
    ownerLevel: 'hub',
    status: 'acknowledged',
    ageMin: 55,
    escalated: false,
  },
  {
    id: 'a6',
    type: 'missed_departure',
    plate: 'KA20 ST 8821',
    hub: 'belgaum',
    ownerLevel: 'hub',
    status: 'resolved',
    ageMin: 120,
    escalated: false,
  },
]

// --- Inbound trucks (heading to a hub) -------------------------------------
// Derived live from moving trucks in the store, but we keep planned loader
// needs here for the panel.
export const DOCK_PLAN = {
  // hubId -> { docksFree, loadersOnShift }
  hubballi: { docksFree: 2, loadersOnShift: 4 },
  pune: { docksFree: 1, loadersOnShift: 3 },
  belgaum: { docksFree: 3, loadersOnShift: 2 },
  bangalore: { docksFree: 2, loadersOnShift: 3 },
  hyderabad: { docksFree: 1, loadersOnShift: 2 },
}
