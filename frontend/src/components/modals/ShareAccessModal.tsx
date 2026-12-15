import { type FormEvent, useEffect, useId, useState } from 'react'
import { grantLeadAccess, listLeadAccess, revokeLeadAccess } from '../../api/leads'
import { ApiError } from '../../api/client'
import type { OrganizationMemberItem } from '../../types/auth'
import { LEAD_PERMISSIONS, type Lead, type LeadAccessItem, type LeadPermission } from '../../types/lead'
import { getErrorMessage } from '../../utils/errors'
import { CloseIcon, RefreshIcon, TrashIcon } from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'

interface ShareAccessModalProps {
  open: boolean
  organizationId: string
  lead: Lead | null
  members: OrganizationMemberItem[]
  membersError?: string | null
  onRetryMembers?: () => void
  onLeadNotFound?: (leadId: string) => void
  onClose: () => void
}

function ShareAccessBody({
  titleId,
  organizationId,
  lead,
  members,
  membersError,
  onRetryMembers,
  onLeadNotFound,
  onClose,
}: Omit<ShareAccessModalProps, 'open' | 'lead'> & { titleId: string; lead: Lead }) {
  const [reloadNonce, setReloadNonce] = useState(0)
  const [grantsState, setGrantsState] = useState<{
    key: string
    items: LeadAccessItem[]
    error: string | null
  }>({
    key: '',
    items: [],
    error: null,
  })

  const [selectedUserId, setSelectedUserId] = useState('')
  const [selectedPermission, setSelectedPermission] = useState<LeadPermission>('VIEW')
  const [isMutating, setIsMutating] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  const queryKey = `${organizationId}:${lead.id}:${reloadNonce}`
  const isLoading = grantsState.key !== queryKey
  const loadError = grantsState.key === queryKey ? grantsState.error : null

  useEffect(() => {
    const controller = new AbortController()

    listLeadAccess(organizationId, lead.id, controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setGrantsState({ key: queryKey, items, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err instanceof ApiError && err.status === 404) {
          onLeadNotFound?.(lead.id)
          onClose()
          return
        }
        setGrantsState((prev) => ({
          key: queryKey,
          items: prev.items,
          error: getErrorMessage(err, 'Unable to load access list.'),
        }))
      })

    return () => controller.abort()
  }, [organizationId, lead.id, queryKey, onLeadNotFound, onClose])

  const eligibleMembers = members.filter((m) => m.user_id !== lead.owner_id)
  const leadName = lead.last_name ? `${lead.first_name} ${lead.last_name}` : lead.first_name

  async function handleGrantSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isMutating || !selectedUserId) return
    setActionError(null)
    setIsMutating(true)
    try {
      const updatedGrant = await grantLeadAccess(organizationId, lead.id, selectedUserId, {
        permission: selectedPermission,
      })
      setGrantsState((prev) => {
        const exists = prev.items.some((item) => item.user_id === updatedGrant.user_id)
        const nextItems = exists
          ? prev.items.map((item) =>
              item.user_id === updatedGrant.user_id ? updatedGrant : item,
            )
          : [...prev.items, updatedGrant]
        return { ...prev, items: nextItems, error: null }
      })
      setSelectedUserId('')
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        onLeadNotFound?.(lead.id)
        onClose()
        return
      }
      if (err instanceof ApiError && err.status === 409) {
        setReloadNonce((n) => n + 1)
      }
      setActionError(getErrorMessage(err, 'Failed to grant access.'))
    } finally {
      setIsMutating(false)
    }
  }

  async function handleUpdateGrant(userId: string, permission: LeadPermission) {
    if (isMutating) return
    setActionError(null)
    setIsMutating(true)
    try {
      const updated = await grantLeadAccess(organizationId, lead.id, userId, { permission })
      setGrantsState((prev) => ({
        ...prev,
        items: prev.items.map((item) => (item.user_id === userId ? updated : item)),
      }))
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        onLeadNotFound?.(lead.id)
        onClose()
        return
      }
      if (err instanceof ApiError && err.status === 409) {
        setReloadNonce((n) => n + 1)
      }
      setActionError(getErrorMessage(err, 'Failed to update permission.'))
    } finally {
      setIsMutating(false)
    }
  }

  async function handleRevoke(userId: string) {
    if (isMutating) return
    setActionError(null)
    setIsMutating(true)
    try {
      await revokeLeadAccess(organizationId, lead.id, userId)
      setGrantsState((prev) => ({
        ...prev,
        items: prev.items.filter((item) => item.user_id !== userId),
      }))
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        onLeadNotFound?.(lead.id)
        onClose()
        return
      }
      setActionError(getErrorMessage(err, 'Failed to revoke access.'))
    } finally {
      setIsMutating(false)
    }
  }

  return (
    <div className="flex flex-col">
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
            Share Lead Access
          </h1>
          <p className="text-[12px] truncate mt-0.5" style={{ color: 'var(--te-ink-muted)' }}>
            {leadName}
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          disabled={isMutating}
          aria-label="Close modal"
          className="te-btn rounded-lg p-1.5 text-[#667085] hover:bg-black/[0.04] hover:text-[#16181D] cursor-pointer"
        >
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="p-5 space-y-5">
        {actionError && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12px] text-[#B91C1C]"
          >
            {actionError}
          </div>
        )}

        <form onSubmit={(e) => void handleGrantSubmit(e)} className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="share-member-select" className="text-[12px] font-semibold">
              Grant or Update Member Access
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
            id="share-member-select"
            name="user_id"
            value={selectedUserId}
            onChange={(e) => setSelectedUserId(e.target.value)}
            disabled={isMutating}
            autoFocus
            className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-2 text-[13px]"
            style={{ borderColor: 'var(--te-border-subtle)' }}
          >
            <option value="">
              {membersError
                ? 'Members list unavailable'
                : eligibleMembers.length === 0
                  ? 'No other active members available'
                  : 'Select an organization member...'}
            </option>
            {eligibleMembers.map((member) => (
              <option key={member.user_id} value={member.user_id}>
                {member.name}
              </option>
            ))}
          </select>

          <fieldset className="flex flex-wrap items-center justify-between gap-3">
            <legend className="sr-only">Permission level</legend>
            <div className="flex items-center gap-4">
              {LEAD_PERMISSIONS.map((perm) => (
                <label
                  key={perm}
                  className="inline-flex items-center gap-1.5 text-[12.5px] cursor-pointer"
                >
                  <input
                    type="radio"
                    name="share_permission"
                    value={perm}
                    checked={selectedPermission === perm}
                    onChange={() => setSelectedPermission(perm)}
                    disabled={isMutating}
                    className="accent-[#0A66FF]"
                  />
                  <span>{perm === 'VIEW' ? 'View only' : 'Can edit'}</span>
                </label>
              ))}
            </div>

            <button
              type="submit"
              disabled={!selectedUserId || isMutating}
              className="te-btn te-btn-gradient rounded-lg px-3.5 py-1.5 text-[12.5px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-50 cursor-pointer"
            >
              {isMutating ? 'Saving...' : 'Grant Access'}
            </button>
          </fieldset>
        </form>

        <div className="border-t pt-4 space-y-2.5" style={{ borderColor: 'var(--te-border-row)' }}>
          <div className="flex items-center justify-between gap-2">
            <h2
              className="text-[11.5px] font-semibold uppercase tracking-[0.05em]"
              style={{ color: 'var(--te-ink-muted)' }}
            >
              Active Shares ({grantsState.items.length})
            </h2>
            <button
              type="button"
              onClick={() => setReloadNonce((n) => n + 1)}
              aria-label="Refresh shares"
              className="te-btn rounded p-1 text-[#667085] hover:bg-black/[0.04] cursor-pointer"
            >
              <RefreshIcon className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            </button>
          </div>

          {loadError ? (
            <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12px] text-[#B91C1C] flex items-center justify-between gap-2">
              <span>{loadError}</span>
              <button
                type="button"
                onClick={() => setReloadNonce((n) => n + 1)}
                className="font-semibold underline cursor-pointer"
              >
                Retry
              </button>
            </div>
          ) : isLoading && grantsState.items.length === 0 ? (
            <p className="text-[12.5px]" style={{ color: 'var(--te-ink-muted)' }}>
              Loading active shares...
            </p>
          ) : grantsState.items.length === 0 ? (
            <p className="text-[12.5px]" style={{ color: 'var(--te-ink-muted)' }}>
              No explicit shares granted on this lead yet.
            </p>
          ) : (
            <ul className="divide-y divide-[#F0F2F5] max-h-[220px] overflow-y-auto">
              {grantsState.items.map((grant) => (
                <li key={grant.id} className="py-2.5 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div
                      className="text-[13px] font-medium truncate"
                      style={{ color: 'var(--te-ink-primary)' }}
                    >
                      {grant.name}
                    </div>
                    <div className="text-[11.5px] truncate" style={{ color: 'var(--te-ink-muted)' }}>
                      {grant.email}
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    <select
                      aria-label={`Permission for ${grant.name}`}
                      value={grant.permission}
                      disabled={isMutating}
                      onChange={(e) =>
                        void handleUpdateGrant(grant.user_id, e.target.value as LeadPermission)
                      }
                      className="te-input rounded-md border bg-white px-2 py-1 text-[12px]"
                      style={{ borderColor: 'var(--te-border-subtle)' }}
                    >
                      <option value="VIEW">VIEW</option>
                      <option value="EDIT">EDIT</option>
                    </select>
                    <button
                      type="button"
                      disabled={isMutating}
                      onClick={() => void handleRevoke(grant.user_id)}
                      aria-label={`Revoke access for ${grant.name}`}
                      title="Revoke access"
                      className="te-btn rounded-md border p-1.5 text-[#B91C1C] border-[#FECACA] hover:bg-[#FEF2F2] disabled:opacity-50 cursor-pointer"
                    >
                      <TrashIcon className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}

export function ShareAccessModal(props: ShareAccessModalProps) {
  const titleId = useId()
  const isOpen = props.open && props.lead !== null

  return (
    <ModalDialog
      open={isOpen}
      onClose={props.onClose}
      titleId={titleId}
      allowLightDismiss={true}
      maxWidthClass="max-w-[500px]"
    >
      {props.lead ? (
        <ShareAccessBody
          titleId={titleId}
          organizationId={props.organizationId}
          lead={props.lead}
          members={props.members}
          membersError={props.membersError}
          onRetryMembers={props.onRetryMembers}
          onLeadNotFound={props.onLeadNotFound}
          onClose={props.onClose}
        />
      ) : null}
    </ModalDialog>
  )
}
