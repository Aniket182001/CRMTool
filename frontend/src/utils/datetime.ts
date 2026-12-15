const dateTimeFormatter = new Intl.DateTimeFormat(undefined, {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})

const shortDateFormatter = new Intl.DateTimeFormat(undefined, {
  day: '2-digit',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
})

export function formatDisplayDateTime(isoString: string | null | undefined): string {
  if (!isoString) return '—'
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return '—'
  return dateTimeFormatter.format(date)
}

export function formatCompactDateTime(isoString: string | null | undefined): string {
  if (!isoString) return 'Unscheduled'
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return 'Unscheduled'
  return shortDateFormatter.format(date)
}

export function isFollowUpOverdue(
  isoString: string | null | undefined,
  nowMs = Date.now(),
): boolean {
  if (!isoString) return false
  const ms = Date.parse(isoString)
  if (Number.isNaN(ms)) return false
  return ms < nowMs
}

export function utcIsoToLocalInput(isoString: string | null | undefined): string {
  if (!isoString) return ''
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function localInputToUtcIso(localValue: string): string | null {
  const trimmed = localValue.trim()
  if (!trimmed) return null
  const parsed = new Date(trimmed)
  if (Number.isNaN(parsed.getTime())) return null
  return parsed.toISOString()
}
