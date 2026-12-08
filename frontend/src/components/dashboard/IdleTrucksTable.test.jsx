import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { IdleTrucksTable } from './IdleTrucksTable'

const rows = [
  {
    id: '1',
    plate: 'KA25 LM 2211',
    hubName: 'Hubballi',
    idleHours: 6.4,
    loadPct: 0,
    reasonLabel: 'Waiting for load',
    ownerLabel: 'Hub mgr · Hubballi',
  },
  {
    id: '2',
    plate: 'MH12 QR 1190',
    hubName: 'Pune',
    idleHours: 3.2,
    loadPct: 100,
    reasonLabel: 'Docks full',
    ownerLabel: 'Hub mgr · Pune',
  },
]

describe('IdleTrucksTable', () => {
  it('renders a row per idle truck with hub, reason and load', () => {
    render(<IdleTrucksTable rows={rows} />)
    expect(screen.getByText('KA25 LM 2211')).toBeInTheDocument()
    expect(screen.getByText('MH12 QR 1190')).toBeInTheDocument()
    expect(screen.getByText('Hubballi')).toBeInTheDocument()
    expect(screen.getByText('Waiting for load')).toBeInTheDocument()
    expect(screen.getByText('Docks full')).toBeInTheDocument()
    expect(screen.getByText('6.4 h')).toBeInTheDocument()
  })

  it('shows the count badge in the header', () => {
    render(<IdleTrucksTable rows={rows} />)
    expect(screen.getByText('2')).toBeInTheDocument()
  })

  it('shows a friendly empty state when nothing is idle', () => {
    render(<IdleTrucksTable rows={[]} />)
    expect(screen.getByText(/No idle trucks right now/i)).toBeInTheDocument()
    expect(screen.queryByText('KA25 LM 2211')).not.toBeInTheDocument()
  })
})
