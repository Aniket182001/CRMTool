import { type FormEvent, useId, useState } from 'react'
import { ApiError } from '../../api/client'
import { transferLeadOwner } from '../../api/leads'
import type { OrganizationMemberItem } from '../../types/auth'
import type { Lead } from '../../types/lead'
import { getErrorMessage } from '../../utils/errors'
import { CloseIcon } from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'

interface TransferOwnerModalProps {
  open: boolean
  organizationId: string
  lead: Lead | null
  currentOwnerName: string
  members: OrganizationMemberItem[]
  membersError?: string | null
  onRetryMembers?: () => void
  onLeadNotFound?: (leadId: string) => void
  onClose: () => void
  onTransferred: (updated: Lead) => void
}

function TransferOwnerBody({
  titleId,
  organizationId,
  lead,
  currentOwnerName,
  members,
  membersError,
  onRetryMembers,
  onLeadNotFound,
  onClose,
  onTransferred,
}: Omit<TransferOwnerModalProps, 'open' | 'lead'> & { titleId: string; lead: Lead }) {
  const [newOwnerId, setNewOwnerId] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const candidates = members.filter((m) => m.user_id !== lead.owner_id)
  const leadName = lead.last_name ? `${lead.first_name} ${lead.last_name}` : lead.first_name

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting || !newOwnerId) return
    setError(null)
    setIsSubmitting(true)
    try {
      const updated = await transferLeadOwner(organizationId, lead.id, {
        new_owner_id: newOwnerId,
      })
      onTransferred(updated)
      onClose()
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        onLeadNotFound?.(lead.id)
        onClose()
        return
      }
      setError(getErrorMessage(err, 'Failed to transfer lead ownership.'))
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
        <div className="min-w-0">
          <h1
            id={titleId}
            className="text-[16px] font-semibold tracking-[-0.02em]"
            style={{ color: 'var(--te-ink-primary)' }}
          >
            Transfer Lead Ownership
          </h1>
          <p className="text-[12px] truncate mt-0.5" style={{ color: 'var(--te-ink-muted)' }}>
            {leadName}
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

      <div className="p-5 space-y-4">
        <div
          className="rounded-lg border px-3.5 py-2.5 text-[12px] leading-relaxed"
          style={{
            backgroundColor: '#FFFBEB',
            borderColor: '#FDE68A',
            color: '#92400E',
          }}
        >
          The former owner loses access to this lead unless they are an Organization Admin or hold
          an explicit share.
        </div>

        {error && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12px] text-[#B91C1C]"
          >
            {error}
          </div>
        )}

        <div className="text-[12.5px]">
          <span style={{ color: 'var(--te-ink-muted)' }}>Current owner: </span>
          <span className="font-semibold" style={{ color: 'var(--te-ink-primary)' }}>
            {currentOwnerName}
          </span>
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="transfer-new-owner" className="text-[12px] font-semibold">
              New Owner <span className="text-[#DC2626]">*</span>
            </label>
            {membersError && onRetryMembers && (
              <button
                type="button"
                onClick={onRetryMembers}
                className="text-[11px] font-semibold text-[#0A66FF] underline cursor-pointer"
              >
                Retry members
              </button>
            )}
          </div>
          <select
            id="transfer-new-owner"
            name="new_owner_id"
            required
            autoFocus
            value={newOwnerId}
            onChange={(e) => setNewOwnerId(e.target.value)}
            disabled={isSubmitting}
            className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-2 text-[13px]"
            style={{ borderColor: 'var(--te-border-subtle)' }}
          >
            <option value="">
              {membersError
                ? 'Members list unavailable'
                : candidates.length === 0
                  ? 'No other active members available'
                  : 'Select new owner...'}
            </option>
            {candidates.map((member) => (
              <option key={member.user_id} value={member.user_id}>
                {member.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div
        className="px-5 py-3.5 border-t flex items-center justify-end gap-2"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <button
          type="button"
          onClick={onClose}
          disabled={isSubmitting}
          className="te-btn rounded-lg border px-3.5 py-1.5 text-[12.5px] font-medium hover:bg-black/[0.03] cursor-pointer"
          style={{
            borderColor: 'var(--te-border-subtle)',
            color: 'var(--te-ink-ui)',
          }}
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={!newOwnerId || isSubmitting}
          className="te-btn te-btn-gradient rounded-lg px-3.5 py-1.5 text-[12.5px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-50 cursor-pointer"
        >
          {isSubmitting ? 'Transferring...' : 'Transfer Ownership'}
        </button>
      </div>
    </form>
  )
}

export function TransferOwnerModal(props: TransferOwnerModalProps) {
  const titleId = useId()
  const isOpen = props.open && props.lead !== null

  return (
    <ModalDialog
      open={isOpen}
      onClose={props.onClose}
      titleId={titleId}
      allowLightDismiss={true}
      maxWidthClass="max-w-[460px]"
    >
      {props.lead ? (
        <TransferOwnerBody
          titleId={titleId}
          organizationId={props.organizationId}
          lead={props.lead}
          currentOwnerName={props.currentOwnerName}
          members={props.members}
          membersError={props.membersError}
          onRetryMembers={props.onRetryMembers}
          onLeadNotFound={props.onLeadNotFound}
          onClose={props.onClose}
          onTransferred={props.onTransferred}
        />
      ) : null}
    </ModalDialog>
  )
}
