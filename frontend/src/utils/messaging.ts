import type { Lead } from '../types/lead'

export const TEMPLATE_VARIABLES = [
  { token: '{{first_name}}', label: 'First Name' },
  { token: '{{name}}', label: 'Full Name' },
  { token: '{{lead_id}}', label: 'Lead ID' },
  { token: '{{course}}', label: 'Course' },
  { token: '{{service_type}}', label: 'Service Type' },
] as const

export function interpolateTemplate(text: string, lead: Lead): string {
  const firstName = lead.first_name?.trim() ?? ''
  const lastName = lead.last_name?.trim() ?? ''
  const fullName = lastName ? `${firstName} ${lastName}`.trim() : firstName
  const effectiveServiceLabel =
    lead.service_type === 'Corporate' && lead.service_name?.trim()
      ? lead.service_name.trim()
      : (lead.service_type?.trim() ?? '')
  const values: Record<string, string> = {
    first_name: firstName,
    name: fullName,
    lead_id: lead.lead_code ?? lead.id,
    course: lead.course?.trim() ?? '',
    service_type: effectiveServiceLabel,
  }

  return text.replace(
    /\{\{(first_name|name|lead_id|course|service_type)\}\}/g,
    (_, key: string) => values[key] ?? '',
  )
}

export function normalizeWhatsAppDigits(phone: string): string | null {
  const trimmed = phone.trim()
  if (!trimmed) return null

  const digits = trimmed.replace(/\D/g, '')
  if (digits.length < 5) {
    return null
  }
  return digits
}

export function buildWhatsAppUrl(phone: string, message: string): string | null {
  const digits = normalizeWhatsAppDigits(phone)
  if (!digits) return null
  return `https://wa.me/${digits}?text=${encodeURIComponent(message)}`
}

export function buildOutlookComposeUrl(
  email: string,
  subject: string,
  body: string,
): string | null {
  const trimmedEmail = email.trim()
  if (!trimmedEmail) return null

  const params = new URLSearchParams()
  params.set('to', trimmedEmail)
  params.set('subject', subject)
  params.set('body', body)

  return `https://outlook.office.com/mail/deeplink/compose?${params.toString()}`
}

export type EmailRecipientPlacement = 'to' | 'cc' | 'bcc'

const EMAIL_PATTERN =
  /^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+$/i

function cleanEmailToken(token: string): string {
  return token.trim().replace(/^["'<(]+|[>"'),;:]+$/g, '').trim()
}

export function isValidEmailAddress(email: string): boolean {
  const trimmed = email.trim()
  if (!trimmed || trimmed.length > 320) return false
  if (trimmed.includes('..')) return false
  const parts = trimmed.split('@')
  if (parts.length !== 2) return false
  const [local, domain] = parts
  if (!local || !domain || local.startsWith('.') || local.endsWith('.')) return false
  const domainLabels = domain.split('.')
  if (domainLabels.length < 2) return false
  const tld = domainLabels[domainLabels.length - 1]
  if (tld.length < 2) return false
  return EMAIL_PATTERN.test(trimmed)
}

export function parseBulkEmails(raw: string): { valid: string[]; invalid: string[] } {
  const valid: string[] = []
  const invalid: string[] = []
  const seenValid = new Set<string>()
  const seenInvalid = new Set<string>()

  function recordToken(candidateRaw: string) {
    const cleaned = cleanEmailToken(candidateRaw)
    if (!cleaned) return
    const lower = cleaned.toLowerCase()
    if (isValidEmailAddress(lower)) {
      if (!seenValid.has(lower)) {
        seenValid.add(lower)
        valid.push(lower)
      }
    } else if (!seenInvalid.has(lower)) {
      seenInvalid.add(lower)
      invalid.push(cleaned)
    }
  }

  // Split first on structural record delimiters (newlines, commas, semicolons, tabs)
  // so display names in "Alice Smith <alice@example.com>" stay attached to their address.
  const segments = raw.split(/[\r\n,;\t]+/)
  for (const segment of segments) {
    const trimmed = segment.trim()
    if (!trimmed) continue

    const bracketMatches = [...trimmed.matchAll(/<([^<>]+)>/g)]
    if (bracketMatches.length > 0) {
      let remainder = trimmed
      for (const match of bracketMatches) {
        recordToken(match[1])
        remainder = remainder.replace(match[0], ' ')
      }
      // If any leftover text still looks like a standalone email or invalid token after stripping display names
      for (const token of remainder.split(/\s+/)) {
        if (token.includes('@')) {
          recordToken(token)
        }
      }
      continue
    }

    for (const token of trimmed.split(/\s+/)) {
      recordToken(token)
    }
  }

  return { valid, invalid }
}

export function mergeUniqueEmails(existing: string[], incoming: string[]): string[] {
  const merged: string[] = []
  const seen = new Set<string>()
  for (const item of [...existing, ...incoming]) {
    const lower = item.trim().toLowerCase()
    if (!lower || seen.has(lower)) continue
    seen.add(lower)
    merged.push(lower)
  }
  return merged
}

export function buildBulkOutlookComposeUrl({
  placement,
  emails,
  subject,
  body,
}: {
  placement: EmailRecipientPlacement
  emails: string[]
  subject: string
  body: string
}): string | null {
  const cleaned = emails.map((e) => e.trim()).filter(Boolean)
  if (cleaned.length === 0) return null

  const params = new URLSearchParams()
  params.set(placement, cleaned.join(','))
  params.set('subject', subject)
  params.set('body', body)

  return `https://outlook.office.com/mail/deeplink/compose?${params.toString()}`
}
