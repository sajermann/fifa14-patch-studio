import { isValidElement, type ReactNode } from 'react'
import { toast as sonner, type ExternalToast } from 'sonner'
import { api, ApiError } from '@/api/client'
import type { NewNotification, NotificationKind } from '@/api/types'
import { currentLang } from '@/i18n'

const QUEUE_KEY = 'f14ps.notifications.pending'
const RETRY_MS = 15000
// what the backend takes (notifications.NewNotification): a longer text is cut instead of refused
const MAX_TITLE = 2000
const MAX_DESCRIPTION = 20000

/** Toast options; `keep` = the message also goes to the notification center (the end of a long task). */
export type NotifyOptions = ExternalToast & { keep?: boolean }

const changeListeners = new Set<() => void>()

/** Called after a notification reaches the backend (the bell and the notifications page refresh). */
export function onNotificationsChanged(listener: () => void) {
  changeListeners.add(listener)
  return () => {
    changeListeners.delete(listener)
  }
}

function readQueue(): NewNotification[] {
  try {
    const raw = localStorage.getItem(QUEUE_KEY)
    const parsed: unknown = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? (parsed as NewNotification[]) : []
  } catch {
    return []
  }
}

function writeQueue(items: NewNotification[]) {
  try {
    if (items.length) localStorage.setItem(QUEUE_KEY, JSON.stringify(items))
    else localStorage.removeItem(QUEUE_KEY)
  } catch {
    /* storage blocked: the queued ones are lost when the page reloads */
  }
}

// notifications waiting for the backend, kept in memory too in case the storage is blocked
let pending: NewNotification[] = readQueue()
let flushing = false
let retryTimer: ReturnType<typeof setTimeout> | undefined

function scheduleRetry() {
  if (retryTimer === undefined && pending.length) {
    retryTimer = setTimeout(() => {
      retryTimer = undefined
      void flushNotifications()
    }, RETRY_MS)
  }
}

/** Sends the queued notifications, oldest first; stops at the first one the backend does not take (still down). */
export async function flushNotifications() {
  if (flushing || !pending.length) return
  flushing = true
  let sent = 0
  try {
    while (pending.length) {
      try {
        await api.addNotification(pending[0])
      } catch (e) {
        // backend down (no answer; through the dev server's proxy, a 5xx): try again later; refused (4xx): drop it,
        // it would never get in
        if (!(e instanceof ApiError) || e.status === 0 || e.status >= 500) break
        console.warn('notification refused', e)
      }
      pending = pending.slice(1)
      writeQueue(pending)
      sent++
    }
  } finally {
    flushing = false
    if (sent) changeListeners.forEach((listener) => listener())
    scheduleRetry()
  }
}

/** The text of what a toast shows; the elements of a list (a description with several lines) go one per line. */
function nodeText(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(nodeText).filter(Boolean).join(node.some((n) => isValidElement(n)) ? '\n' : '')
  return isValidElement<{ children?: ReactNode }>(node) ? nodeText(node.props.children) : ''
}

const text = (value: ReactNode | (() => ReactNode)) => nodeText(typeof value === 'function' ? value() : value)

function record(kind: NotificationKind, message: ReactNode | (() => ReactNode), options?: NotifyOptions) {
  const title = text(message)
  if (!title) return // nothing the list could show
  const description = text(options?.description)
  pending = [
    ...pending,
    {
      kind,
      title: title.slice(0, MAX_TITLE),
      ...(description ? { description: description.slice(0, MAX_DESCRIPTION) } : {}),
      created_at: new Date().toISOString(),
      language: currentLang(),
    },
  ]
  writeQueue(pending)
  void flushNotifications()
}

type Show = (message: ReactNode | (() => ReactNode), options?: NotifyOptions) => string | number

function shower(kind: NotificationKind, show: Show): Show {
  return (message, options) => {
    const { keep = kind === 'error', ...rest } = options ?? {}
    if (keep) record(kind, message, rest)
    return show(message, rest)
  }
}

/** The app's toasts: same calls as sonner's `toast`. Errors and the messages with `keep: true` (the end of a long task:
 * import, export, build, install) also go to the notification center (kept by the backend; queued in the browser while
 * the backend does not answer); the ones of quick actions (saving an item) are only shown. Import this, never sonner directly. */
export const toast = Object.assign((message: ReactNode | (() => ReactNode), options?: NotifyOptions) => shower('info', sonner)(message, options), {
  success: shower('success', sonner.success),
  error: shower('error', sonner.error),
  warning: shower('warning', sonner.warning),
  info: shower('info', sonner.info),
  dismiss: sonner.dismiss,
})

scheduleRetry()
