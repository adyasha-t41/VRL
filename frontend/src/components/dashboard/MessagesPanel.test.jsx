import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { MessagesPanel } from './MessagesPanel'

const messages = [
  {
    id: 1,
    created_at: '2026-12-09T03:00:00Z',
    direction: 'outbound',
    phone: '+911111111111',
    role: 'hub_manager',
    alert_id: 1,
    body: 'Alert #1: MH12AB1234 held at Pune',
    status: 'mock',
  },
  {
    id: 2,
    created_at: '2026-12-09T03:05:00Z',
    direction: 'outbound',
    phone: '+912222222222',
    role: 'fleet_manager',
    alert_id: 5,
    body: 'Alert #5: KA01JK7788 stopped',
    status: 'mock',
  },
  {
    id: 3,
    created_at: '2026-12-09T03:06:00Z',
    direction: 'inbound',
    phone: '+913333333333',
    role: null,
    alert_id: null,
    body: 'hello',
    status: 'received',
  },
]

const input = () => screen.queryByRole('textbox', { name: 'Message' })

describe('MessagesPanel log', () => {
  it('shows every message with its status and alert id, newest first', () => {
    render(<MessagesPanel messages={messages} whatsappMode="twilio" />)
    expect(
      screen.getByText('Alert #1: MH12AB1234 held at Pune'),
    ).toBeInTheDocument()
    expect(screen.getByText('received')).toBeInTheDocument()
    expect(screen.getByText('· alert #5')).toBeInTheDocument()
    const text = document.body.textContent
    expect(text.indexOf('hello')).toBeLessThan(text.indexOf('Alert #5'))
    expect(text.indexOf('Alert #5')).toBeLessThan(text.indexOf('Alert #1'))
  })

  it('shows an empty state', () => {
    render(<MessagesPanel messages={[]} whatsappMode="twilio" />)
    expect(screen.getByText('No messages yet.')).toBeInTheDocument()
  })
})

describe('MessagesPanel reply input', () => {
  it('is hidden in twilio mode, where people reply on their own phones', () => {
    render(<MessagesPanel messages={messages} whatsappMode="twilio" />)
    expect(input()).toBeNull()
    expect(screen.queryByLabelText('Send as')).toBeNull()
    expect(screen.queryByRole('button', { name: /Send/ })).toBeNull()
  })

  it('is hidden until the mode is known', () => {
    render(<MessagesPanel messages={messages} whatsappMode={null} />)
    expect(input()).toBeNull()
  })

  it('is shown in mock mode', () => {
    render(<MessagesPanel messages={messages} whatsappMode="mock" />)
    expect(input()).toBeInTheDocument()
  })

  it('offers each outgoing recipient once, labelled by role, and never an incoming number', () => {
    render(<MessagesPanel messages={messages} whatsappMode="mock" />)
    const options = screen.getAllByRole('option').map((o) => o.textContent)
    expect(options).toEqual([
      'Hub mgr · +911111111111',
      'Fleet mgr · +912222222222',
    ])
  })

  it('has nobody to send as, and cannot send, before any message went out', () => {
    render(<MessagesPanel messages={[]} whatsappMode="mock" />)
    expect(screen.getByText('No recipients yet')).toBeInTheDocument()
    fireEvent.change(input(), { target: { value: 'ack 1' } })
    expect(screen.getByRole('button', { name: /Send/ })).toBeDisabled()
  })

  it('sends the typed text as the chosen phone and shows the bot reply', async () => {
    const onSend = vi.fn().mockResolvedValue('Alert 5 acknowledged.')
    render(
      <MessagesPanel messages={messages} whatsappMode="mock" onSend={onSend} />,
    )
    fireEvent.change(screen.getByLabelText('Send as'), {
      target: { value: '+912222222222' },
    })
    fireEvent.change(input(), { target: { value: '  ack 5  ' } })
    fireEvent.click(screen.getByRole('button', { name: /Send/ }))
    await waitFor(() =>
      expect(screen.getByText('Alert 5 acknowledged.')).toBeInTheDocument(),
    )
    expect(onSend).toHaveBeenCalledWith('+912222222222', 'ack 5')
    expect(input()).toHaveValue('')
  })

  it('defaults to the first recipient', async () => {
    const onSend = vi.fn().mockResolvedValue('ok')
    render(
      <MessagesPanel messages={messages} whatsappMode="mock" onSend={onSend} />,
    )
    fireEvent.change(input(), { target: { value: 'ack 1' } })
    fireEvent.click(screen.getByRole('button', { name: /Send/ }))
    await waitFor(() =>
      expect(onSend).toHaveBeenCalledWith('+911111111111', 'ack 1'),
    )
  })

  it('shows the error and keeps the text when sending fails', async () => {
    const onSend = vi.fn().mockRejectedValue(new Error('POST failed (404)'))
    render(
      <MessagesPanel messages={messages} whatsappMode="mock" onSend={onSend} />,
    )
    fireEvent.change(input(), { target: { value: 'ack 1' } })
    fireEvent.click(screen.getByRole('button', { name: /Send/ }))
    await waitFor(() =>
      expect(
        screen.getByText(/Could not send: POST failed \(404\)/),
      ).toBeInTheDocument(),
    )
    expect(input()).toHaveValue('ack 1')
  })
})
