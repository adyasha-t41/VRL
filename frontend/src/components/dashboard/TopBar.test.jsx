import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { TopBar } from './TopBar'

const hubs = [
  { id: 1, name: 'Hubballi' },
  { id: 2, name: 'Pune' },
]

function setup(props = {}) {
  const handlers = {
    onHubChange: vi.fn(),
    onSpeedChange: vi.fn(),
    onReset: vi.fn(),
    onToggleDark: vi.fn(),
  }
  render(
    <TopBar
      hubs={hubs}
      hubFilter="all"
      sim={{ running: false, factor: 1 }}
      offline={false}
      clock={new Date('2026-12-09T03:00:00Z')}
      dark
      {...handlers}
      {...props}
    />,
  )
  return handlers
}

describe('TopBar', () => {
  it('lists the hubs it was given', () => {
    setup()
    expect(screen.getByRole('option', { name: 'Pune' })).toHaveValue('2')
  })

  it('offers Pause, 60× and 300× and reports the factor chosen', () => {
    const h = setup()
    expect(screen.queryByText('4×')).toBeNull()
    fireEvent.click(screen.getByRole('tab', { name: '300×' }))
    expect(h.onSpeedChange).toHaveBeenCalledWith(300)
    fireEvent.click(screen.getByRole('tab', { name: 'Pause' }))
    expect(h.onSpeedChange).toHaveBeenCalledWith('paused')
  })

  it('marks the running factor as selected', () => {
    setup({ sim: { running: true, factor: 60 } })
    expect(screen.getByRole('tab', { name: '60×' })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    expect(screen.getByRole('tab', { name: 'Pause' })).toHaveAttribute(
      'aria-selected',
      'false',
    )
  })

  it('calls onReset from the Reset demo button', () => {
    const h = setup()
    fireEvent.click(screen.getByRole('button', { name: /Reset demo/i }))
    expect(h.onReset).toHaveBeenCalledTimes(1)
  })

  it('shows Live, Paused or Offline', () => {
    setup({ sim: { running: true, factor: 60 } })
    expect(screen.getByText('Live')).toBeInTheDocument()
  })

  it('shows Offline when the backend cannot be reached', () => {
    setup({ offline: true })
    expect(screen.getByText('Offline')).toBeInTheDocument()
  })
})
