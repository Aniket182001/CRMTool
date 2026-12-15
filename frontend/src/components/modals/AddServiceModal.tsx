import { type FormEvent, useId, useState } from 'react'
import { ApiError } from '../../api/client'
import { addLeadService } from '../../api/leads'
import type { LeadServiceItem } from '../../types/lead'
import { getErrorMessage } from '../../utils/errors'
import { CloseIcon } from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'
import { ServiceTypeInput } from '../common/ServiceTypeInput'

interface AddServiceModalProps {
  open: boolean
  organizationId: string
  leadId: string
  leadName: string
  serviceTypeSuggestions: string[]
  onClose: () => void
  onAdded: (created: LeadServiceItem) => void
  onLeadNotFound?: (leadId: string) => void
}

function AddServiceModalBody({
  titleId,
  organizationId,
  leadId,
  leadName,
  serviceTypeSuggestions,
  onClose,
  onAdded,
  onLeadNotFound,
}: Omit<AddServiceModalProps, 'open'> & { titleId: string }) {
  const [serviceName, setServiceName] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) return
    setError(null)

    const trimmed = serviceName.trim()
    if (!trimmed) {
      setError('Service or product name is required.')
      return
    }

    setIsSubmitting(true)
    try {
      const created = await addLeadService(organizationId, leadId, { service_name: trimmed })
      onAdded(created)
      onClose()
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        onLeadNotFound?.(leadId)
      }
      setError(getErrorMessage(err, 'Failed to add service or product.'))
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <form onSubmit={(e) => void handleSubmit(e)} aria-labelledby={titleId} className="flex flex-col">
      <div
        className="px-5 py-4 border-b flex items-center justify-between gap-3"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <div>
          <h1
            id={titleId}
            className="text-[16px] font-semibold tracking-[-0.02em]"
            style={{ color: 'var(--te-ink-primary)' }}
          >
            Add Services or Products
          </h1>
          <p className="text-[12px] mt-0.5" style={{ color: 'var(--te-ink-muted)' }}>
            Assign a service, course, or product to {leadName}.
          </p>
        </div>

        <button
          type="button"
          onClick={onClose}
          disabled={isSubmitting}
          aria-label="Close modal"
          className="te-btn rounded-lg p-1.5 text-[#667085] hover:bg-black/[0.04] hover:text-[#16181D] cursor-pointer"
        >
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="p-5 space-y-3">
        {error && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2 text-[12.5px] text-[#B91C1C]"
          >
            {error}
          </div>
        )}

        <div className="space-y-1.5">
          <label
            htmlFor="modal-service-type"
            className="block text-[12px] font-medium"
            style={{ color: 'var(--te-ink-ui)' }}
          >
            Service Type <span className="text-[#DC2626]">*</span>
          </label>
          <ServiceTypeInput
            id="modal-service-type"
            name="service_name"
            value={serviceName}
            onChange={setServiceName}
            suggestions={serviceTypeSuggestions}
            disabled={isSubmitting}
            placeholder="Type or select service or product name"
          />
        </div>
      </div>

      <div
        className="px-5 py-3.5 border-t flex items-center justify-end gap-2 bg-white"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <button
          type="button"
          onClick={onClose}
          disabled={isSubmitting}
          className="te-btn rounded-lg border px-3.5 py-1.5 text-[13px] font-medium hover:bg-black/[0.03] cursor-pointer"
          style={{
            borderColor: 'var(--te-border-subtle)',
            color: 'var(--te-ink-ui)',
          }}
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={isSubmitting}
          className="te-btn te-btn-gradient rounded-lg px-4 py-1.5 text-[13px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-60 transition-all cursor-pointer"
        >
          {isSubmitting ? 'Adding...' : 'Add Service / Product'}
        </button>
      </div>
    </form>
  )
}

export function AddServiceModal(props: AddServiceModalProps) {
  const titleId = useId()

  return (
    <ModalDialog
      open={props.open}
      onClose={props.onClose}
      titleId={titleId}
      allowLightDismiss={false}
      maxWidthClass="max-w-[440px]"
    >
      <AddServiceModalBody
        titleId={titleId}
        organizationId={props.organizationId}
        leadId={props.leadId}
        leadName={props.leadName}
        serviceTypeSuggestions={props.serviceTypeSuggestions}
        onClose={props.onClose}
        onAdded={props.onAdded}
        onLeadNotFound={props.onLeadNotFound}
      />
    </ModalDialog>
  )
}
