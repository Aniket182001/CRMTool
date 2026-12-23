import type { NotificationItem } from '../types/notification'

export type DesktopNotificationPermissionState =
  | 'unsupported'
  | 'default'
  | 'granted'
  | 'denied'

const ALERTED_STORAGE_PREFIX = 'te_notif_alerted_v1_'
const MAX_STORED_ALERTED_IDS = 150

let sharedAudioContext: AudioContext | null = null

function getAudioContextConstructor(): typeof AudioContext | null {
  if (typeof window === 'undefined') return null
  const win = window as Window & {
    AudioContext?: typeof AudioContext
    webkitAudioContext?: typeof AudioContext
  }
  return win.AudioContext ?? win.webkitAudioContext ?? null
}

function getOrCreateAudioContext(): AudioContext | null {
  const AudioCtx = getAudioContextConstructor()
  if (!AudioCtx) return null
  if (!sharedAudioContext) {
    try {
      sharedAudioContext = new AudioCtx()
    } catch {
      return null
    }
  }
  return sharedAudioContext
}

/** Warm up the Web Audio context from an explicit user click so later polling chimes play smoothly. */
export function primeNotificationAudio(): void {
  const ctx = getOrCreateAudioContext()
  if (!ctx || ctx.state !== 'suspended') return
  ctx.resume().catch(() => {
    // Ignore autoplay restriction errors until user interacts again
  })
}

/** Play an unobtrusive two-note sine chime (soft volume, short decay). */
export async function playNotificationChime(): Promise<boolean> {
  const ctx = getOrCreateAudioContext()
  if (!ctx) return false

  try {
    if (ctx.state === 'suspended') {
      await ctx.resume()
    }
    if (ctx.state !== 'running') {
      return false
    }

    const now = ctx.currentTime
    const notes = [
      { freq: 783.99, start: 0, duration: 0.16, gain: 0.065 }, // G5
      { freq: 1046.5, start: 0.085, duration: 0.24, gain: 0.07 }, // C6
    ]

    for (const note of notes) {
      const osc = ctx.createOscillator()
      const gainNode = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.setValueAtTime(note.freq, now + note.start)

      gainNode.gain.setValueAtTime(0.0001, now + note.start)
      gainNode.gain.exponentialRampToValueAtTime(note.gain, now + note.start + 0.015)
      gainNode.gain.exponentialRampToValueAtTime(0.0001, now + note.start + note.duration)

      osc.connect(gainNode)
      gainNode.connect(ctx.destination)

      osc.start(now + note.start)
      osc.stop(now + note.start + note.duration + 0.02)
    }
    return true
  } catch {
    return false
  }
}

export function getDesktopNotificationPermission(): DesktopNotificationPermissionState {
  if (typeof window === 'undefined' || typeof window.Notification === 'undefined') {
    return 'unsupported'
  }
  const perm = window.Notification.permission
  if (perm === 'granted' || perm === 'denied' || perm === 'default') {
    return perm
  }
  return 'default'
}

export async function requestDesktopNotificationPermission(): Promise<DesktopNotificationPermissionState> {
  if (typeof window === 'undefined' || typeof window.Notification === 'undefined') {
    return 'unsupported'
  }
  try {
    const result = await window.Notification.requestPermission()
    if (result === 'granted' || result === 'denied' || result === 'default') {
      return result
    }
  } catch {
    // Ignore permission prompt failures cleanly
  }
  return getDesktopNotificationPermission()
}

export function showDesktopNotification(
  item: NotificationItem,
  onSelect?: (item: NotificationItem) => void,
): boolean {
  if (getDesktopNotificationPermission() !== 'granted') {
    return false
  }
  try {
    const popup = new window.Notification(item.title, {
      body: item.message,
      tag: `trackedge-notif-${item.id}`,
      silent: true,
    })
    popup.onclick = () => {
      try {
        window.focus()
      } catch {
        // Ignore window focus restrictions
      }
      onSelect?.(item)
      popup.close()
    }
    window.setTimeout(() => {
      try {
        popup.close()
      } catch {
        // Ignore already-closed desktop notifications
      }
    }, 6000)
    return true
  } catch {
    return false
  }
}

export function loadAlertedNotificationIds(userId: string): string[] {
  if (typeof window === 'undefined' || !userId) return []
  try {
    const raw = window.localStorage.getItem(`${ALERTED_STORAGE_PREFIX}${userId}`)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.filter((id): id is string => typeof id === 'string')
  } catch {
    return []
  }
}

export function persistAlertedNotificationIds(userId: string, ids: string[]): void {
  if (typeof window === 'undefined' || !userId) return
  try {
    const deduped = Array.from(new Set(ids)).slice(-MAX_STORED_ALERTED_IDS)
    window.localStorage.setItem(
      `${ALERTED_STORAGE_PREFIX}${userId}`,
      JSON.stringify(deduped),
    )
  } catch {
    // Ignore storage quota or private mode issues
  }
}

export function parseNotificationTimestampMs(isoTimestamp: string): number {
  const trimmed = isoTimestamp.trim()
  if (!trimmed) return Number.NaN
  const hasExplicitTimezone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(trimmed)
  const normalized =
    !hasExplicitTimezone && trimmed.includes('T') ? `${trimmed}Z` : trimmed
  return Date.parse(normalized)
}

export function formatNotificationRelativeTime(isoTimestamp: string): string {
  const timestampMs = parseNotificationTimestampMs(isoTimestamp)
  if (Number.isNaN(timestampMs)) return ''
  const date = new Date(timestampMs)

  const diffSeconds = Math.round((Date.now() - timestampMs) / 1000)
  if (diffSeconds < 45) return 'Just now'
  if (diffSeconds < 3600) return `${Math.max(1, Math.floor(diffSeconds / 60))}m ago`
  if (diffSeconds < 86400) return `${Math.floor(diffSeconds / 3600)}h ago`

  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  }).format(date)
}
