import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { KpiCards } from './KpiCards'

describe('KpiCards', () => {
  const kpis = {
    idleNow: 5,
    atHubCount: 8,
    avgHours: 4.2,
    onTimePct: 73,
    openAlerts: 3,
    acknowledged: 1,
  }

  it('renders all four KPI labels', () => {
    render(<KpiCards kpis={kpis} />)
    expect(screen.getByText('Idle trucks now')).toBeInTheDocument()
    expect(screen.getByText('Avg hours at hub')).toBeInTheDocument()
    expect(screen.getByText('On-time departures')).toBeInTheDocument()
    expect(screen.getByText('Open alerts')).toBeInTheDocument()
  })

  it('renders the KPI values', () => {
    render(<KpiCards kpis={kpis} />)
    expect(screen.getByText('5')).toBeInTheDocument() // idle now
    expect(screen.getByText('4.2')).toBeInTheDocument() // avg hours
    expect(screen.getByText('73')).toBeInTheDocument() // on-time %
    expect(screen.getByText('3')).toBeInTheDocument() // open alerts
  })
})
