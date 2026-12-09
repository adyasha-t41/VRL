import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { KpiCards } from './KpiCards'

// Shape of GET /kpis (only the fields the cards read).
const kpis = {
  idle_trucks: 2,
  at_hub: 10,
  avg_minutes_at_hub: 252,
  on_time_departure_pct: 64,
  open_alerts: 5,
  acknowledged_alerts: 1,
}

describe('KpiCards', () => {
  it('renders all four KPI labels', () => {
    render(<KpiCards kpis={kpis} />)
    expect(screen.getByText('Idle trucks now')).toBeInTheDocument()
    expect(screen.getByText('Avg hours at hub')).toBeInTheDocument()
    expect(screen.getByText('On-time departures')).toBeInTheDocument()
    expect(screen.getByText('Open alerts')).toBeInTheDocument()
  })

  it('renders the values, converting average minutes to hours', () => {
    render(<KpiCards kpis={kpis} />)
    expect(screen.getByText('2')).toBeInTheDocument()
    expect(screen.getByText('4.2')).toBeInTheDocument() // 252 min
    expect(screen.getByText('64')).toBeInTheDocument()
    expect(screen.getByText('5')).toBeInTheDocument()
    expect(screen.getByText('10 trucks currently at hubs')).toBeInTheDocument()
    expect(screen.getByText('1 acknowledged, being worked')).toBeInTheDocument()
  })

  it('shows dashes for values the backend has not computed', () => {
    render(
      <KpiCards
        kpis={{
          ...kpis,
          avg_minutes_at_hub: null,
          on_time_departure_pct: null,
        }}
      />,
    )
    expect(screen.getAllByText('—')).toHaveLength(2)
  })

  it('shows dashes before the first response arrives', () => {
    render(<KpiCards kpis={null} />)
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(4)
  })
})
