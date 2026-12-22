import { type FormEvent, useId, useState } from 'react'
import type { LeadPaymentStatus } from '../../types/lead'
import { computeLivePaymentTotal, formatPaymentAmount, validatePaymentInputs } from '../../utils/payment'
import { CloseIcon } from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'

export interface PaymentConfirmPayload {
  payment_status: LeadPaymentStatus
  payment_paid_amount: number | null
  payment_remaining_amount: number
}

interface PaymentFieldsSectionProps {
  idPrefix: string
  paymentStatus: LeadPaymentStatus
  onPaymentStatusChange: (next: LeadPaymentStatus) => void
  paidInput: string
  onPaidInputChange: (next: string) => void
  remainingInput: string
  onRemainingInputChange: (next: string) => void
  disabled?: boolean
}

export function PaymentFieldsSection({
  idPrefix,
  paymentStatus,
  onPaymentStatusChange,
  paidInput,
  onPaidInputChange,
  remainingInput,
  onRemainingInputChange,
  disabled = false,
}: PaymentFieldsSectionProps) {
  const liveTotal = computeLivePaymentTotal(paymentStatus, paidInput, remainingInput)

  return (
    <div className="space-y-3">
      <div className="space-y-1.5">
        <span className="block text-[12px] font-medium text-[#111827]">
          Payment Completion <span className="text-[#DC2626]">*</span>
        </span>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <label
            htmlFor={`${idPrefix}-full`}
            className={`flex items-start gap-2.5 rounded-lg border px-3 py-2.5 cursor-pointer transition-colors ${
              paymentStatus === 'FULL'
                ? 'border-[#10B981] ring-1 ring-[#10B981]/35 bg-white'
                : 'border-[#E5E7EB] bg-[#F8FAFC] hover:bg-white'
            }`}
          >
            <input
              id={`${idPrefix}-full`}
              type="radio"
              name={`${idPrefix}-payment-status`}
              value="FULL"
              checked={paymentStatus === 'FULL'}
              onChange={() => onPaymentStatusChange('FULL')}
              disabled={disabled}
              className="mt-0.5 accent-[#059669]"
            />
            <span className="min-w-0">
              <span className="block text-[12.5px] font-semibold text-[#111827]">
                100% Payment Complete
              </span>
              <span className="block text-[11px] text-[#4B5563]">
                Full fee paid, zero balance left.
              </span>
            </span>
          </label>

          <label
            htmlFor={`${idPrefix}-partial`}
            className={`flex items-start gap-2.5 rounded-lg border px-3 py-2.5 cursor-pointer transition-colors ${
              paymentStatus === 'PARTIAL'
                ? 'border-[#F59E0B] ring-1 ring-[#F59E0B]/35 bg-white'
                : 'border-[#E5E7EB] bg-[#F8FAFC] hover:bg-white'
            }`}
          >
            <input
              id={`${idPrefix}-partial`}
              type="radio"
              name={`${idPrefix}-payment-status`}
              value="PARTIAL"
              checked={paymentStatus === 'PARTIAL'}
              onChange={() => onPaymentStatusChange('PARTIAL')}
              disabled={disabled}
              className="mt-0.5 accent-[#D97706]"
            />
            <span className="min-w-0">
              <span className="block text-[12.5px] font-semibold text-[#111827]">
                Amount Remaining
              </span>
              <span className="block text-[11px] text-[#4B5563]">
                Partial or pending balance to track.
              </span>
            </span>
          </label>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="space-y-1">
          <label htmlFor={`${idPrefix}-paid`} className="block text-[12px] font-medium">
            {paymentStatus === 'FULL' ? 'Total Amount Paid' : 'Amount Paid'}
          </label>
          <input
            id={`${idPrefix}-paid`}
            name="payment_paid_amount"
            type="number"
            min="0"
            step="0.01"
            inputMode="decimal"
            placeholder={paymentStatus === 'FULL' ? 'e.g. 50000 (optional)' : 'e.g. 15000'}
            value={paidInput}
            onChange={(e) => onPaidInputChange(e.target.value)}
            disabled={disabled}
            className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#FCFCFC] focus:bg-white px-3 py-1.5 text-[13px] tabular-nums text-[#111827]"
          />
        </div>

        {paymentStatus === 'PARTIAL' ? (
          <div className="space-y-1">
            <label htmlFor={`${idPrefix}-remaining`} className="block text-[12px] font-medium">
              Amount Remaining <span className="text-[#DC2626]">*</span>
            </label>
            <input
              id={`${idPrefix}-remaining`}
              name="payment_remaining_amount"
              type="number"
              min="0.01"
              step="0.01"
              required
              inputMode="decimal"
              placeholder="e.g. 35000"
              value={remainingInput}
              onChange={(e) => onRemainingInputChange(e.target.value)}
              disabled={disabled}
              className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#FCFCFC] focus:bg-white px-3 py-1.5 text-[13px] tabular-nums text-[#111827]"
            />
          </div>
        ) : (
          <div className="space-y-1">
            <span className="block text-[12px] font-medium text-[#4B5563]">Amount Remaining</span>
            <div className="rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-3 py-1.5 text-[13px] font-semibold tabular-nums text-[#047857]">
              0 (100% Paid)
            </div>
          </div>
        )}
      </div>

      {liveTotal !== null && (
        <div className="flex items-center justify-between rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-3 py-1.5 text-[12px]">
          <span className="text-[#4B5563] font-medium">Total Fee (Paid + Remaining)</span>
          <span className="font-semibold tabular-nums text-[#111827]">
            {formatPaymentAmount(liveTotal)}
          </span>
        </div>
      )}
    </div>
  )
}

interface PaymentTrackingModalProps {
  open: boolean
  mode: 'enroll' | 'update'
  leadName: string
  initialStatus?: LeadPaymentStatus | null
  initialPaidAmount?: number | null
  initialRemainingAmount?: number | null
  isSubmitting?: boolean
  externalError?: string | null
  onClose: () => void
  onConfirm: (payload: PaymentConfirmPayload) => Promise<void> | void
}

function PaymentTrackingModalBody({
  titleId,
  mode,
  leadName,
  initialStatus,
  initialPaidAmount,
  initialRemainingAmount,
  isSubmitting = false,
  externalError = null,
  onClose,
  onConfirm,
}: Omit<PaymentTrackingModalProps, 'open'> & { titleId: string }) {
  const fieldIdPrefix = useId()
  const [paymentStatus, setPaymentStatus] = useState<LeadPaymentStatus>(initialStatus ?? 'FULL')
  const [paidInput, setPaidInput] = useState<string>(() =>
    initialPaidAmount !== null && initialPaidAmount !== undefined ? String(initialPaidAmount) : '',
  )
  const [remainingInput, setRemainingInput] = useState<string>(() =>
    initialRemainingAmount !== null &&
    initialRemainingAmount !== undefined &&
    initialRemainingAmount > 0
      ? String(initialRemainingAmount)
      : '',
  )
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) return
    setError(null)

    const result = validatePaymentInputs(paymentStatus, paidInput, remainingInput)
    if (!result.valid) {
      setError(result.error)
      return
    }

    await onConfirm({
      payment_status: result.payment_status,
      payment_paid_amount: result.payment_paid_amount,
      payment_remaining_amount: result.payment_remaining_amount,
    })
  }

  const displayError = error ?? externalError

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-col">
      <div className="px-5 py-4 border-b border-[#E5E7EB] flex items-center justify-between gap-3">
        <div>
          <h2 id={titleId} className="text-[16px] font-semibold text-[#111827]">
            {mode === 'enroll' ? 'Confirm Enrollment & Payment' : 'Update Payment Tracking'}
          </h2>
          <p className="text-[12px] text-[#4B5563] mt-0.5">
            {mode === 'enroll'
              ? `Specify whether payment for ${leadName} is 100% complete or has a balance remaining.`
              : `Update paid and remaining amounts for ${leadName}.`}
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          disabled={isSubmitting}
          aria-label="Close payment modal"
          className="te-btn rounded-lg p-1.5 text-[#4B5563] hover:bg-[#F3F4F6] cursor-pointer"
        >
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="px-5 py-4 space-y-3.5">
        {displayError && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12.5px] text-[#B91C1C]"
          >
            {displayError}
          </div>
        )}

        <PaymentFieldsSection
          idPrefix={fieldIdPrefix}
          paymentStatus={paymentStatus}
          onPaymentStatusChange={(next) => {
            setPaymentStatus(next)
            setError(null)
          }}
          paidInput={paidInput}
          onPaidInputChange={(next) => {
            setPaidInput(next)
            if (error) setError(null)
          }}
          remainingInput={remainingInput}
          onRemainingInputChange={(next) => {
            setRemainingInput(next)
            if (error) setError(null)
          }}
          disabled={isSubmitting}
        />
      </div>

      <div className="px-5 py-3.5 border-t border-[#E5E7EB] flex items-center justify-end gap-2 bg-[#F8FAFC]">
        <button
          type="button"
          onClick={onClose}
          disabled={isSubmitting}
          className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-3.5 py-1.5 text-[12.5px] font-medium text-[#111827] hover:bg-[#F8FAFC] cursor-pointer"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={isSubmitting}
          className="te-btn te-btn-accent rounded-lg px-4 py-1.5 text-[12.5px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-60 cursor-pointer"
        >
          {isSubmitting
            ? 'Saving...'
            : mode === 'enroll'
              ? 'Confirm Enrollment'
              : 'Save Payment'}
        </button>
      </div>
    </form>
  )
}

export function PaymentTrackingModal(props: PaymentTrackingModalProps) {
  const titleId = useId()
  return (
    <ModalDialog
      open={props.open}
      onClose={props.onClose}
      titleId={titleId}
      allowLightDismiss={false}
      maxWidthClass="max-w-[500px]"
    >
      <PaymentTrackingModalBody
        titleId={titleId}
        mode={props.mode}
        leadName={props.leadName}
        initialStatus={props.initialStatus}
        initialPaidAmount={props.initialPaidAmount}
        initialRemainingAmount={props.initialRemainingAmount}
        isSubmitting={props.isSubmitting}
        externalError={props.externalError}
        onClose={props.onClose}
        onConfirm={props.onConfirm}
      />
    </ModalDialog>
  )
}
