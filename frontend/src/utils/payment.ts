import type { LeadPaymentStatus } from '../types/lead'

const NUMBER_FORMATTER = new Intl.NumberFormat('en-IN', {
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
})

export function formatPaymentAmount(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return NUMBER_FORMATTER.format(value)
}

export function getPaymentStatusLabel(status: LeadPaymentStatus | null | undefined): string {
  if (status === 'FULL') return '100% Complete'
  if (status === 'PARTIAL') return 'Amount Remaining'
  return 'Not Recorded'
}

export type PaymentValidationResult =
  | {
      valid: true
      payment_status: LeadPaymentStatus
      payment_paid_amount: number | null
      payment_remaining_amount: number
    }
  | {
      valid: false
      error: string
    }

function parseNonNegativeAmount(raw: string): number | null | typeof Number.NaN {
  const trimmed = raw.trim()
  if (!trimmed) return null
  const num = Number(trimmed)
  if (!Number.isFinite(num) || num < 0) return Number.NaN
  return Math.round(num * 100) / 100
}

export function validatePaymentInputs(
  paymentStatus: LeadPaymentStatus,
  paidInput: string,
  remainingInput: string,
): PaymentValidationResult {
  const parsedPaid = parseNonNegativeAmount(paidInput)
  if (Number.isNaN(parsedPaid)) {
    return { valid: false, error: 'Paid amount must be 0 or greater.' }
  }

  if (paymentStatus === 'FULL') {
    return {
      valid: true,
      payment_status: 'FULL',
      payment_paid_amount: parsedPaid,
      payment_remaining_amount: 0,
    }
  }

  const parsedRemaining = parseNonNegativeAmount(remainingInput)
  if (parsedRemaining === null || Number.isNaN(parsedRemaining) || parsedRemaining <= 0) {
    return {
      valid: false,
      error: 'Please enter the remaining amount (must be greater than 0).',
    }
  }

  return {
    valid: true,
    payment_status: 'PARTIAL',
    payment_paid_amount: parsedPaid ?? 0,
    payment_remaining_amount: parsedRemaining,
  }
}

export function computeLivePaymentTotal(
  paymentStatus: LeadPaymentStatus,
  paidInput: string,
  remainingInput: string,
): number | null {
  const paid = parseNonNegativeAmount(paidInput)
  const rem = paymentStatus === 'FULL' ? 0 : parseNonNegativeAmount(remainingInput)
  if (Number.isNaN(paid) || Number.isNaN(rem)) return null
  if (paid === null && (rem === null || rem === 0)) return null
  return Math.round(((paid ?? 0) + (rem ?? 0)) * 100) / 100
}
