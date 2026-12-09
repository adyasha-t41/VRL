import { useState } from 'react'
import { ArrowDownLeft, ArrowUpRight, MessageSquare, Send } from 'lucide-react'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Select } from '@/components/ui/select'
import { ownerLabel } from '@/data/labels'
import { recipients } from '@/store/useDashboard'

const SHOWN = 100 // newest messages kept on screen; the log itself can grow

const STATUS_VARIANT = {
  mock: 'muted',
  queued: 'warn',
  sent: 'ok',
  failed: 'danger',
  received: 'info',
  reply: 'info',
}

/** Pretend to be a manager: pick who, type a message, see the bot's answer. */
function MockReply({ messages, onSend }) {
  const options = recipients(messages)
  const [chosen, setChosen] = useState('')
  const [text, setText] = useState('')
  const [sending, setSending] = useState(false)
  const [result, setResult] = useState(null) // { reply } or { error }

  const phone = options.some((o) => o.phone === chosen)
    ? chosen
    : options[0]?.phone
  const disabled = !phone || sending

  async function submit(e) {
    e.preventDefault()
    const body = text.trim()
    if (!body || disabled) return
    setSending(true)
    try {
      setResult({ reply: await onSend(phone, body) })
      setText('')
    } catch (err) {
      setResult({ error: err.message })
    } finally {
      setSending(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-2 border-t px-4 py-3 sm:px-5">
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">Send as</span>
          <Select
            value={phone ?? ''}
            onChange={(e) => setChosen(e.target.value)}
            disabled={options.length === 0}
            className="w-64"
            aria-label="Send as"
          >
            {options.length === 0 ? (
              <option value="">No recipients yet</option>
            ) : null}
            {options.map((o) => (
              <option key={o.phone} value={o.phone}>
                {o.label}
              </option>
            ))}
          </Select>
        </label>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="e.g. ack 1 no_driver"
          aria-label="Message"
          className="h-9 min-w-48 flex-1 rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        />
        <Button type="submit" size="sm" disabled={disabled || !text.trim()}>
          <Send className="size-3.5" />
          Send
        </Button>
      </div>
      <div aria-live="polite" className="min-h-5 text-xs">
        {result?.error ? (
          <span className="text-danger">Could not send: {result.error}</span>
        ) : result ? (
          <span className="text-muted-foreground">
            Bot replied: <span className="text-foreground">{result.reply}</span>
          </span>
        ) : null}
      </div>
    </form>
  )
}

function Row({ m }) {
  const outbound = m.direction === 'outbound'
  const Icon = outbound ? ArrowUpRight : ArrowDownLeft
  return (
    <div className="rounded-lg border p-3">
      <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <Icon className="size-3.5" />
          <span className="font-medium text-foreground">
            {outbound ? 'To' : 'From'} {m.role ? ownerLabel(m.role) : m.phone}
          </span>
          {m.role ? <span className="tabular-nums">{m.phone}</span> : null}
          {m.alert_id != null ? <span>· alert #{m.alert_id}</span> : null}
        </span>
        <span className="flex items-center gap-2">
          <Badge variant={STATUS_VARIANT[m.status] ?? 'muted'}>
            {m.status}
          </Badge>
          <span className="tabular-nums">
            {new Date(m.created_at).toLocaleTimeString([], {
              hour: '2-digit',
              minute: '2-digit',
            })}
          </span>
        </span>
      </div>
      <p className="mt-1.5 whitespace-pre-line text-sm">{m.body}</p>
    </div>
  )
}

/**
 * WhatsApp log (newest first). The reply box is mock-mode only: in twilio
 * mode real people reply on their phones, so it is not rendered at all.
 */
export function MessagesPanel({ messages, whatsappMode, onSend }) {
  const newest = messages.slice(-SHOWN).reverse()
  return (
    <Card className="flex flex-col">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <MessageSquare className="size-4 text-muted-foreground" />
          WhatsApp messages
          <Badge variant="muted" className="ml-1">
            {messages.length}
          </Badge>
        </CardTitle>
        <CardDescription>
          Alerts sent to staff and their replies, newest first.
        </CardDescription>
      </CardHeader>
      <CardContent className="max-h-[420px] space-y-2.5 overflow-y-auto scroll-thin px-4 pb-4 sm:px-5 sm:pb-5">
        {newest.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted-foreground">
            No messages yet.
          </p>
        ) : (
          newest.map((m) => <Row key={m.id} m={m} />)
        )}
      </CardContent>
      {whatsappMode === 'mock' ? (
        <MockReply messages={messages} onSend={onSend} />
      ) : null}
    </Card>
  )
}
