import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { AlertFeed } from './AlertFeed'

const alerts = [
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
    type: 'held_at_hub',
    plate: 'KA25 NP 4532',
    hub: 'hubballi',
    ownerLevel: 'hub',
    status: 'acknowledged',
    ageMin: 55,
    escalated: false,
  },
  {
    id: 'a3',
    type: 'missed_departure',
    plate: 'KA20 ST 8821',
    hub: 'belgaum',
    ownerLevel: 'hub',
    status: 'resolved',
    ageMin: 120,
    escalated: false,
  },
]

describe('AlertFeed', () => {
  it('renders each alert with its type, plate and status', () => {
    render(<AlertFeed alerts={alerts} />)
    expect(screen.getByText('Stopped on route')).toBeInTheDocument()
    expect(screen.getByText('KA20 EF 9012')).toBeInTheDocument()
    expect(screen.getByText('Open')).toBeInTheDocument()
    expect(screen.getByText('Acknowledged')).toBeInTheDocument()
    expect(screen.getByText('Resolved')).toBeInTheDocument()
  })

  it('flags escalated alerts', () => {
    render(<AlertFeed alerts={alerts} />)
    expect(screen.getByText('Escalated')).toBeInTheDocument()
  })

  it('shows the decision taken (owner), reflecting WhatsApp replies', () => {
    render(<AlertFeed alerts={alerts} />)
    expect(screen.getByText(/Waiting for Fleet mgr/i)).toBeInTheDocument()
    expect(screen.getByText(/Taken by Hub mgr/i)).toBeInTheDocument()
    expect(screen.getByText(/Resolved by Hub mgr/i)).toBeInTheDocument()
  })

  it('is read-only: it exposes no ack/resolve action buttons', () => {
    render(<AlertFeed alerts={alerts} />)
    // The dashboard only reflects decisions; actions happen on WhatsApp.
    expect(screen.queryByRole('button')).toBeNull()
  })
})
