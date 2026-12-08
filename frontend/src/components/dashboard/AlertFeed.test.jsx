import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { AlertFeed } from './AlertFeed'

const alerts = [
  {
    id: 1,
    typeKey: 'stopped_on_route',
    typeLabel: 'Stopped on route',
    typeHint: 'Not moving, outside any hub',
    plate: 'KA20 EF 9012',
    hubName: 'Hubballi',
    ownerLabel: 'Fleet mgr',
    status: 'open',
    ageMin: 44,
    escalated: true,
  },
  {
    id: 2,
    typeKey: 'held_at_hub',
    typeLabel: 'Held at hub',
    typeHint: 'Parked longer than planned',
    plate: 'KA25 NP 4532',
    hubName: 'Hubballi',
    ownerLabel: 'Hub mgr · Hubballi',
    status: 'acknowledged',
    ageMin: 55,
    escalated: false,
  },
  {
    id: 3,
    typeKey: 'departure_delayed',
    typeLabel: 'Departure delayed',
    typeHint: 'Past planned departure time',
    plate: 'KA20 ST 8821',
    hubName: 'Belgaum',
    ownerLabel: 'Hub mgr · Belgaum',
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
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('shows an all-clear message when there are no alerts', () => {
    render(<AlertFeed alerts={[]} />)
    expect(screen.getByText(/All clear/i)).toBeInTheDocument()
  })
})
