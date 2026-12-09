import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { AlertFeed } from './AlertFeed'

const alerts = [
  {
    id: 5,
    type: 'stopped_on_route',
    truck_no: 'KA01JK7788',
    hub_name: 'Bengaluru',
    owner_role: 'fleet_manager',
    status: 'open',
    age_minutes: 44,
    is_escalated: true,
  },
  {
    id: 1,
    type: 'held_at_hub',
    truck_no: 'MH12AB1234',
    hub_name: 'Pune',
    owner_role: 'hub_manager',
    status: 'acknowledged',
    age_minutes: 55,
    is_escalated: false,
  },
  {
    id: 4,
    type: 'ready_not_dispatched',
    truck_no: 'KA22EF9012',
    hub_name: 'Bengaluru',
    owner_role: 'hub_manager',
    status: 'resolved',
    age_minutes: 120,
    is_escalated: false,
  },
]

describe('AlertFeed', () => {
  it('renders each alert with its type, truck and status', () => {
    render(<AlertFeed alerts={alerts} />)
    expect(screen.getByText('Stopped on route')).toBeInTheDocument()
    expect(screen.getByText('Ready, not dispatched')).toBeInTheDocument()
    expect(screen.getByText('KA01JK7788')).toBeInTheDocument()
    expect(screen.getByText('Open')).toBeInTheDocument()
    expect(screen.getByText('Acknowledged')).toBeInTheDocument()
    expect(screen.getByText('Resolved')).toBeInTheDocument()
  })

  it('flags only escalated alerts', () => {
    render(<AlertFeed alerts={alerts} />)
    expect(screen.getAllByText('Escalated')).toHaveLength(1)
  })

  it('shows who the alert sits with, from owner_role', () => {
    render(<AlertFeed alerts={alerts} />)
    expect(screen.getByText(/Waiting for Fleet mgr/i)).toBeInTheDocument()
    expect(screen.getByText(/Taken by Hub mgr · Pune/i)).toBeInTheDocument()
    expect(
      screen.getByText(/Resolved by Hub mgr · Bengaluru/i),
    ).toBeInTheDocument()
  })

  it('lists open alerts first, then acknowledged, then resolved', () => {
    render(<AlertFeed alerts={[...alerts].reverse()} />)
    const text = document.body.textContent
    expect(text.indexOf('KA01JK7788')).toBeLessThan(text.indexOf('MH12AB1234'))
    expect(text.indexOf('MH12AB1234')).toBeLessThan(text.indexOf('KA22EF9012'))
  })

  it('is read-only: it exposes no ack/resolve action buttons', () => {
    render(<AlertFeed alerts={alerts} />)
    expect(screen.queryByRole('button')).toBeNull()
  })
})
