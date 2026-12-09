import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { IdleTrucksTable } from './IdleTrucksTable'

const rows = [
  {
    truck_no: 'KA25CD5678',
    hub_name: 'Hubballi',
    minutes_at_hub: 384,
    load_pct: 0,
    delay_reason: 'waiting_load',
    owner_role: 'hub_manager',
  },
  {
    truck_no: 'MH12AB1234',
    hub_name: 'Pune',
    minutes_at_hub: 192,
    load_pct: 100,
    delay_reason: null,
    owner_role: 'fleet_manager',
  },
]

describe('IdleTrucksTable', () => {
  it('renders a row per idle truck with hub, reason, wait and owner', () => {
    render(<IdleTrucksTable rows={rows} />)
    expect(screen.getByText('KA25CD5678')).toBeInTheDocument()
    expect(screen.getByText('Hubballi')).toBeInTheDocument()
    expect(screen.getByText('Waiting for load')).toBeInTheDocument()
    expect(screen.getByText('6.4 h')).toBeInTheDocument()
    expect(screen.getByText('3.2 h')).toBeInTheDocument()
    expect(screen.getByText('Hub mgr · Hubballi')).toBeInTheDocument()
    expect(screen.getByText('Fleet mgr')).toBeInTheDocument()
  })

  it('shows a dash when no reason has been given yet', () => {
    render(<IdleTrucksTable rows={rows} />)
    expect(screen.getByText('—')).toBeInTheDocument()
  })

  it('shows the count badge in the header', () => {
    render(<IdleTrucksTable rows={rows} />)
    expect(screen.getByText('2')).toBeInTheDocument()
  })

  it('shows a friendly empty state when nothing is idle', () => {
    render(<IdleTrucksTable rows={[]} />)
    expect(screen.getByText(/No idle trucks right now/i)).toBeInTheDocument()
    expect(screen.queryByText('KA25CD5678')).not.toBeInTheDocument()
  })
})
