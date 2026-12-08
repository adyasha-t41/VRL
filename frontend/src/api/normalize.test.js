import { describe, expect, it } from 'vitest'
import {
  buildLiveViewModel,
  ownerLabel,
  reasonLabel,
  truckKind,
} from './normalize'

describe('truckKind', () => {
  it('maps backend TruckStatus to a dashboard kind', () => {
    expect(truckKind({ status: 'at_hub', is_idle: true })).toBe('idle')
    expect(truckKind({ status: 'at_hub', is_idle: false })).toBe('dock')
    expect(truckKind({ status: 'in_workshop' })).toBe('maintenance')
    expect(truckKind({ status: 'stopped' })).toBe('alert')
    expect(truckKind({ status: 'in_transit' })).toBe('moving')
  })
})

describe('ownerLabel', () => {
  it('reads the escalation owner', () => {
    expect(ownerLabel('hub_manager', 'Pune')).toBe('Hub mgr · Pune')
    expect(ownerLabel('fleet_manager')).toBe('Fleet mgr')
    expect(ownerLabel('director')).toBe('Director')
    expect(ownerLabel(null)).toBe('—')
  })
})

describe('reasonLabel', () => {
  it('humanises delay reasons', () => {
    expect(reasonLabel('waiting_load')).toBe('Waiting for load')
    expect(reasonLabel('no_driver')).toBe('No driver')
    expect(reasonLabel(null)).toBe('—')
  })
})

const data = {
  hubs: [
    { id: 1, name: 'Hubballi' },
    { id: 2, name: 'Pune' },
  ],
  trucks: [
    {
      truck_no: 'T1',
      status: 'at_hub',
      is_idle: true,
      hub_id: 1,
      hub_name: 'Hubballi',
      minutes_at_hub: 384,
      load_pct: 0,
      delay_reason: 'waiting_load',
      owner_role: 'hub_manager',
    },
    {
      truck_no: 'T2',
      status: 'at_hub',
      is_idle: false,
      hub_id: 2,
      hub_name: 'Pune',
      minutes_at_hub: 30,
      load_pct: 55,
    },
    {
      truck_no: 'T3',
      status: 'in_transit',
      origin_hub_name: 'Pune',
      destination_hub_name: 'Hubballi',
      eta_minutes: 48,
      load_pct: 40,
    },
    {
      truck_no: 'T4',
      status: 'stopped',
      origin_hub_name: 'Hubballi',
      destination_hub_name: 'Bangalore',
      eta_minutes: 140,
      load_pct: 72,
    },
    { truck_no: 'T5', status: 'in_workshop', hub_id: 2, hub_name: 'Pune' },
  ],
  kpis: {
    idle_trucks: 1,
    at_hub: 2,
    avg_minutes_at_hub: 207,
    on_time_departure_pct: 75,
    open_alerts: 2,
    acknowledged_alerts: 1,
    delay_reason_counts: { waiting_load: 2, repair: 1 },
  },
  alerts: [
    {
      id: 9,
      truck_no: 'T1',
      type: 'held_at_hub',
      status: 'open',
      hub_id: 1,
      hub_name: 'Hubballi',
      owner_role: 'hub_manager',
      is_escalated: false,
      age_minutes: 72,
    },
  ],
}

describe('buildLiveViewModel (all hubs)', () => {
  const vm = buildLiveViewModel(data, 'all')

  it('maps KPIs from KpiOut', () => {
    expect(vm.kpis.idleNow).toBe(1)
    expect(vm.kpis.atHubCount).toBe(2)
    expect(vm.kpis.avgHours).toBeCloseTo(207 / 60, 5)
    expect(vm.kpis.onTimePct).toBe(75)
    expect(vm.kpis.openAlerts).toBe(3) // open + acknowledged
    expect(vm.kpis.acknowledged).toBe(1)
  })

  it('builds idle rows with hours, reason and owner', () => {
    expect(vm.idleRows).toHaveLength(1)
    const r = vm.idleRows[0]
    expect(r.plate).toBe('T1')
    expect(r.hubName).toBe('Hubballi')
    expect(r.idleHours).toBeCloseTo(6.4, 5)
    expect(r.reasonLabel).toBe('Waiting for load')
    expect(r.ownerLabel).toBe('Hub mgr · Hubballi')
  })

  it('lists inbound trucks soonest-ETA first and flags delays', () => {
    expect(vm.inbound.map((t) => t.plate)).toEqual(['T3', 'T4'])
    expect(vm.inbound[1].delayed).toBe(true)
    expect(vm.inbound[0].destName).toBe('Hubballi')
  })

  it('maps alerts and reason counts', () => {
    expect(vm.alerts[0].typeLabel).toBe('Held at hub')
    expect(vm.reasons[0]).toEqual({
      key: 'waiting_load',
      label: 'Waiting for load',
      count: 2,
    })
  })
})

describe('buildLiveViewModel (single hub)', () => {
  it('scopes idle and inbound to the selected hub', () => {
    const vm = buildLiveViewModel(data, '1') // Hubballi
    expect(vm.selectedHubName).toBe('Hubballi')
    expect(vm.idleRows.map((t) => t.plate)).toEqual(['T1'])
    expect(vm.inbound.map((t) => t.plate)).toEqual(['T3']) // only -> Hubballi
  })
})
