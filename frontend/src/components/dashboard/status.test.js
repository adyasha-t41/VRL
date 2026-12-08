import { describe, expect, it } from 'vitest'
import { ALERT_STATUS, TRUCK_STATUS, fmtHours, fmtMins } from './status'

describe('fmtMins', () => {
  it('shows minutes under an hour', () => {
    expect(fmtMins(45)).toBe('45m')
  })
  it('shows hours and minutes', () => {
    expect(fmtMins(135)).toBe('2h 15m')
  })
  it('drops minutes on a whole hour', () => {
    expect(fmtMins(120)).toBe('2h')
  })
  it('handles missing values', () => {
    expect(fmtMins(null)).toBe('—')
  })
})

describe('fmtHours', () => {
  it('formats to one decimal with a unit', () => {
    expect(fmtHours(6.44)).toBe('6.4 h')
  })
  it('handles missing values', () => {
    expect(fmtHours(null)).toBe('—')
  })
})

describe('status maps', () => {
  it('has a plain-language label for every truck status', () => {
    for (const s of ['moving', 'idle', 'alert', 'dock', 'maintenance']) {
      expect(TRUCK_STATUS[s].label).toBeTruthy()
    }
  })
  it('has a label + variant for every alert status', () => {
    for (const s of ['open', 'acknowledged', 'resolved']) {
      expect(ALERT_STATUS[s].label).toBeTruthy()
      expect(ALERT_STATUS[s].variant).toBeTruthy()
    }
  })
})
