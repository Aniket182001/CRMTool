import { Fragment, type FormEvent, type KeyboardEvent, useEffect, useId, useMemo, useState } from 'react'
import { ApiError } from '../../api/client'
import {
  createLeadComment,
  deleteLeadService,
  listLeadActivities,
  listLeadServices,
  updateLead,
} from '../../api/leads'
import {
  LEAD_STATUSES,
  type Lead,
  type LeadServiceItem,
  type LeadStatus,
  type LeadTimelineItem,
  type LeadUpdate,
  type SortOrder,
  type TimelineEntryType,
} from '../../types/lead'
import {
  formatDisplayDateTime,
  isFollowUpOverdue,
  localInputToUtcIso,
  utcIsoToLocalInput,
} from '../../utils/datetime'
import { getErrorMessage } from '../../utils/errors'
import { EmptyState } from '../common/EmptyState'
import {
  ArchiveIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  CommentIcon,
  LayersIcon,
  LockIcon,
  PanelRightIcon,
  PlusIcon,
  RefreshIcon,
  TemplateIcon,
  TrashIcon,
} from '../common/Icons'
import { PermissionBadge, StatusBadge } from '../common/StatusBadge'
import { ModalDialog } from '../common/ModalDialog'
import { AddServiceModal } from '../modals/AddServiceModal'
import { type PaymentConfirmPayload, PaymentTrackingModal } from '../modals/PaymentTrackingModal'

interface ActivityConsolePaneProps {
  lead: Lead
  ownerName: string
  serviceTypeSuggestions?: string[]
  onLeadUpdated: (updated: Lead) => void
  onServiceAdded?: () => void
  onLeadNotFound?: (leadId: string) => void
  onOpenDetailsDrawer?: () => void
  compactHeader?: boolean
}

type ConsoleTab = 'comment' | 'services'

const TIMELINE_PAGE_SIZE = 50

const CONSOLE_TAB_OPTIONS: ReadonlyArray<{
  value: ConsoleTab
  label: string
  Icon: typeof CommentIcon
}> = [
  { value: 'comment', label: 'Comments', Icon: CommentIcon },
  { value: 'services', label: 'Services', Icon: TemplateIcon },
]

function LeadActionComposer({
  lead,
  onSuccess,
  onLeadNotFound,
}: {
  lead: Lead
  onSuccess: (result: { updatedLead?: Lead; createdComment?: LeadTimelineItem }) => void
  onLeadNotFound?: (leadId: string) => void
}) {
  const leadSyncKey = `${lead.id}:${lead.status}:${lead.next_follow_up ?? ''}`
  const [syncedLeadKey, setSyncedLeadKey] = useState(leadSyncKey)
  const [statusDraft, setStatusDraft] = useState<LeadStatus>(lead.status)
  const [followUpDraft, setFollowUpDraft] = useState<string>(() =>
    utcIsoToLocalInput(lead.next_follow_up),
  )
  const [content, setContent] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [isEnrollPaymentOpen, setIsEnrollPaymentOpen] = useState(false)
  const [enrollPaymentError, setEnrollPaymentError] = useState<string | null>(null)
  const [isMemberEnrollConfirmOpen, setIsMemberEnrollConfirmOpen] = useState(false)
  const enrollConfirmTitleId = useId()

  if (syncedLeadKey !== leadSyncKey) {
    setSyncedLeadKey(leadSyncKey)
    setStatusDraft(lead.status)
    setFollowUpDraft(utcIsoToLocalInput(lead.next_follow_up))
  }

  const isSystemAdmin = lead.current_user_permission === 'ADMIN'
  const canEdit = lead.current_user_permission !== 'VIEW'
  const isArchived = lead.archived_at !== null
  const isEnrolledLockedForMember = !isSystemAdmin && lead.status === 'Enrolled'
  const leadDisplayName = lead.last_name ? `${lead.first_name} ${lead.last_name}` : lead.first_name

  function buildDraftSaveRequest(): {
    payload: LeadUpdate
    trimmedComment: string
    hasLeadChanges: boolean
    hasComment: boolean
  } | null {
    const payload: LeadUpdate = {}
    if (!isEnrolledLockedForMember) {
      if (statusDraft !== lead.status) {
        payload.status = statusDraft
      }

      const nextIso = localInputToUtcIso(followUpDraft)
      if (followUpDraft.trim() !== '' && nextIso === null) {
        setError('Please enter a valid follow-up date and time.')
        return null
      }

      const originalLocal = utcIsoToLocalInput(lead.next_follow_up)
      if (followUpDraft !== originalLocal) {
        payload.next_follow_up = nextIso
      }
    }

    const trimmedComment = isArchived ? '' : content.trim()
    if (trimmedComment.length > 5000) {
      setError('Comment cannot exceed 5,000 characters.')
      return null
    }

    const hasLeadChanges = Object.keys(payload).length > 0
    const hasComment = trimmedComment.length > 0

    if (!hasLeadChanges && !hasComment) {
      setNotice(
        isEnrolledLockedForMember
          ? 'Add a comment to post.'
          : isArchived
            ? 'No status or follow-up changes to save.'
            : 'Add a comment or change status / follow-up to save.',
      )
      return null
    }

    return { payload, trimmedComment, hasLeadChanges, hasComment }
  }

  async function executeSave(
    payload: LeadUpdate,
    trimmedComment: string,
    hasLeadChanges: boolean,
    hasComment: boolean,
  ): Promise<boolean> {
    setIsSubmitting(true)
    let updatedLead: Lead | undefined
    let createdComment: LeadTimelineItem | undefined

    try {
      if (hasLeadChanges) {
        updatedLead = await updateLead(lead.id, payload)
      }
      if (hasComment) {
        createdComment = await createLeadComment(lead.id, {
          content: trimmedComment,
        })
        setContent('')
      }

      if (updatedLead && createdComment) {
        setNotice('Status / follow-up updated and comment posted.')
      } else if (updatedLead) {
        setNotice('Status / follow-up updated.')
      }

      onSuccess({ updatedLead, createdComment })
      return true
    } catch (err) {
      if (updatedLead) {
        onSuccess({ updatedLead })
      }
      if (err instanceof ApiError && err.status === 404) {
        onLeadNotFound?.(lead.id)
      }
      const msg = getErrorMessage(
        err,
        updatedLead
          ? 'Status updated, but failed to post comment.'
          : 'Unable to save update or post comment.',
      )
      setError(msg)
      setEnrollPaymentError(msg)
      return false
    } finally {
      setIsSubmitting(false)
    }
  }

  async function submitAction() {
    if (!canEdit || isSubmitting) return
    setError(null)
    setNotice(null)
    setEnrollPaymentError(null)

    const built = buildDraftSaveRequest()
    if (!built) return

    if (built.payload.status === 'Enrolled' && lead.status !== 'Enrolled') {
      if (isSystemAdmin) {
        setIsEnrollPaymentOpen(true)
      } else {
        setIsMemberEnrollConfirmOpen(true)
      }
      return
    }

    await executeSave(
      built.payload,
      built.trimmedComment,
      built.hasLeadChanges,
      built.hasComment,
    )
  }

  async function handleConfirmEnrollPayment(paymentPayload: PaymentConfirmPayload) {
    if (isSubmitting) return
    setEnrollPaymentError(null)
    const built = buildDraftSaveRequest()
    if (!built) {
      setIsEnrollPaymentOpen(false)
      return
    }

    const ok = await executeSave(
      {
        ...built.payload,
        ...paymentPayload,
      },
      built.trimmedComment,
      true,
      built.hasComment,
    )
    if (ok) {
      setIsEnrollPaymentOpen(false)
    }
  }

  async function handleConfirmMemberEnroll() {
    if (isSubmitting) return
    const built = buildDraftSaveRequest()
    if (!built) {
      setIsMemberEnrollConfirmOpen(false)
      return
    }
    const ok = await executeSave(
      built.payload,
      built.trimmedComment,
      built.hasLeadChanges,
      built.hasComment,
    )
    if (ok) {
      setIsMemberEnrollConfirmOpen(false)
    }
  }

  function handleFormSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void submitAction()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.nativeEvent.isComposing) return
    if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
      event.preventDefault()
      void submitAction()
    }
  }

  if (!canEdit) {
    return (
      <div className="px-5 py-3.5 border-t border-[#E5E7EB] bg-[#F8FAFC] flex items-center gap-2 text-[12.5px] text-[#4B5563]">
        <LockIcon className="h-3.5 w-3.5 shrink-0 text-[#6B7280]" />
        <span>View-only permission — status updates and commenting are disabled on this lead.</span>
      </div>
    )
  }

  return (
    <>
      <form
        onSubmit={handleFormSubmit}
        aria-label="Update lead status, follow-up, and post comment"
        className="px-4 xl:px-5 py-3 border-t border-[#E5E7EB] bg-white space-y-2.5"
      >
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <div className="min-w-0">
          <label
            htmlFor="te-lead-status-select"
            className="block text-[11px] font-semibold uppercase tracking-[0.05em] text-[#4B5563] mb-1"
          >
            Lead Status
          </label>
          <select
            id="te-lead-status-select"
            name="status"
            value={statusDraft}
            onChange={(e) => {
              setStatusDraft(e.target.value as LeadStatus)
              setError(null)
              setNotice(null)
            }}
            disabled={isSubmitting || isEnrolledLockedForMember}
            className="te-input h-[36px] w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-2.5 text-[12.5px] text-[#111827] disabled:bg-[#F3F4F6] disabled:text-[#6B7280] disabled:cursor-not-allowed transition-colors"
          >
            {LEAD_STATUSES.map((status) => (
              <option key={status} value={status}>
                {status}
              </option>
            ))}
          </select>
          {isSystemAdmin && statusDraft === 'Enrolled' && lead.status !== 'Enrolled' && (
            <p className="mt-1 text-[11px] font-medium text-[#047857]">
              Payment status will be prompted when you save.
            </p>
          )}
          {!isSystemAdmin && statusDraft === 'Enrolled' && lead.status !== 'Enrolled' && (
            <p className="mt-1 text-[11px] font-medium text-[#B45309]">
              One-time action: enrolling locks this lead from further member edits.
            </p>
          )}
        </div>

        <div className="min-w-0">
          <div className="flex items-center justify-between mb-1 gap-1">
            <label
              htmlFor="te-next-followup-input"
              className="block text-[11px] font-semibold uppercase tracking-[0.05em] text-[#4B5563] truncate"
            >
              Next Follow Up
            </label>
            {followUpDraft && !isEnrolledLockedForMember && (
              <button
                type="button"
                onClick={() => {
                  setFollowUpDraft('')
                  setError(null)
                  setNotice(null)
                }}
                disabled={isSubmitting}
                className="text-[11px] font-semibold text-[#0A66FF] hover:text-[#111827] hover:underline cursor-pointer shrink-0"
              >
                Clear
              </button>
            )}
          </div>
          <input
            id="te-next-followup-input"
            name="next_follow_up"
            type="datetime-local"
            value={followUpDraft}
            onChange={(e) => {
              setFollowUpDraft(e.target.value)
              setError(null)
              setNotice(null)
            }}
            disabled={isSubmitting || isEnrolledLockedForMember}
            className="te-input h-[36px] w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-2.5 text-[12.5px] text-[#111827] disabled:bg-[#F3F4F6] disabled:text-[#6B7280] disabled:cursor-not-allowed transition-colors"
          />
        </div>
      </div>

      {isEnrolledLockedForMember && (
        <div className="rounded-lg border border-[#FDE68A] bg-[#FFFBEB] px-3 py-1.5 flex items-center gap-2 text-[11.5px] text-[#92400E]">
          <LockIcon className="h-3.5 w-3.5 shrink-0" />
          <span>
            Enrolled leads are locked for members — only an admin can edit details or change status.
          </span>
        </div>
      )}

      {isArchived ? (
        <div className="flex flex-wrap sm:flex-nowrap items-center justify-between gap-2 pt-0.5">
          <div className="flex items-center gap-2 text-[12px] text-[#4B5563]">
            <ArchiveIcon className="h-3.5 w-3.5 shrink-0 text-[#6B7280]" />
            <span>This lead is archived. Restore it to post new comments.</span>
          </div>
          <button
            type="submit"
            disabled={isSubmitting}
            className="te-btn te-btn-dark ml-auto shrink-0 h-[36px] min-w-[124px] rounded-lg px-3.5 text-[12.5px] font-semibold text-white bg-[#16181D] hover:bg-[#272A33] disabled:opacity-60 transition-colors cursor-pointer whitespace-nowrap"
          >
            {isSubmitting ? 'Saving...' : 'Save & Post'}
          </button>
        </div>
      ) : (
        <div className="flex flex-wrap sm:flex-nowrap items-end gap-2">
          <div className="flex-1 min-w-[180px]">
            {content.length > 4500 && (
              <div className="flex justify-end mb-1">
                <span className="text-[11px] tabular-nums text-[#6B7280]">
                  {content.trim().length}/5000
                </span>
              </div>
            )}
            <textarea
              id="te-comment-composer"
              name="content"
              rows={1}
              maxLength={5000}
              value={content}
              onChange={(e) => {
                setContent(e.target.value)
                if (error) setError(null)
                if (notice) setNotice(null)
              }}
              onKeyDown={handleKeyDown}
              disabled={isSubmitting}
              aria-label="Comment or note"
              placeholder={
                isEnrolledLockedForMember
                  ? 'Add a note or comment... (Ctrl/Cmd + Enter to post)'
                  : 'Add a call summary or note... (Ctrl/Cmd + Enter to save & post)'
              }
              aria-invalid={error ? 'true' : undefined}
              className={`te-input block w-full h-[36px] min-h-[36px] max-h-[160px] resize-y rounded-lg border bg-[#F8FAFC] focus:bg-white px-3 py-[7px] text-[12.5px] leading-[20px] text-[#111827] placeholder:text-[#6B7280] transition-colors ${
                error ? 'border-[#DC2626]' : 'border-[#E5E7EB]'
              }`}
            />
          </div>
          <button
            type="submit"
            disabled={isSubmitting}
            className="te-btn te-btn-dark ml-auto shrink-0 h-[36px] min-w-[124px] rounded-lg px-3.5 text-[12.5px] font-semibold text-white bg-[#16181D] hover:bg-[#272A33] disabled:opacity-60 transition-colors cursor-pointer whitespace-nowrap"
          >
            {isSubmitting
              ? 'Saving...'
              : isEnrolledLockedForMember
                ? 'Post Comment'
                : 'Save & Post'}
          </button>
        </div>
      )}

      {(error || notice) && (
        <div
          role="status"
          aria-live="polite"
          className={`text-[12px] ${error ? 'text-[#B91C1C]' : 'text-[#15803D]'}`}
        >
          {error ?? notice}
        </div>
      )}
      </form>

      <PaymentTrackingModal
        open={isEnrollPaymentOpen}
        mode="enroll"
        leadName={leadDisplayName}
        initialStatus={lead.payment_status}
        initialPaidAmount={lead.payment_paid_amount}
        initialRemainingAmount={lead.payment_remaining_amount}
        isSubmitting={isSubmitting}
        externalError={enrollPaymentError}
        onClose={() => {
          if (!isSubmitting) {
            setIsEnrollPaymentOpen(false)
            setEnrollPaymentError(null)
          }
        }}
        onConfirm={handleConfirmEnrollPayment}
      />

      <ModalDialog
        open={isMemberEnrollConfirmOpen}
        onClose={() => {
          if (!isSubmitting) setIsMemberEnrollConfirmOpen(false)
        }}
        titleId={enrollConfirmTitleId}
        maxWidthClass="max-w-md"
        allowLightDismiss={!isSubmitting}
      >
        <div className="p-5 space-y-4">
          <div className="space-y-1.5">
            <h2
              id={enrollConfirmTitleId}
              className="text-[16px] font-semibold tracking-[-0.01em] text-[#111827]"
            >
              Confirm One-Time Enrollment
            </h2>
            <p className="text-[13px] leading-relaxed text-[#4B5563]">
              Once you change <strong className="text-[#111827]">{leadDisplayName}</strong> to{' '}
              <strong className="text-[#047857]">Enrolled</strong>, this lead will be{' '}
              <strong className="text-[#111827]">locked for members</strong>. You will no longer
              be able to edit lead details, services, or change its status &mdash; only an admin of
              the system can make changes from that point.
            </p>
          </div>
          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => setIsMemberEnrollConfirmOpen(false)}
              className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-3.5 py-1.5 text-[12.5px] font-medium text-[#111827] hover:bg-[#F8FAFC] disabled:opacity-50 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => void handleConfirmMemberEnroll()}
              className="te-btn te-btn-accent rounded-lg px-3.5 py-1.5 text-[12.5px] font-semibold text-white bg-[#059669] hover:bg-[#047857] disabled:opacity-60 transition-colors cursor-pointer"
            >
              {isSubmitting ? 'Enrolling...' : 'Confirm Enrollment'}
            </button>
          </div>
        </div>
      </ModalDialog>
    </>
  )
}

export function ActivityConsolePane({
  lead,
  ownerName,
  serviceTypeSuggestions = [],
  onLeadUpdated,
  onServiceAdded,
  onLeadNotFound,
  onOpenDetailsDrawer,
  compactHeader = false,
}: ActivityConsolePaneProps) {
  const [activeTab, setActiveTab] = useState<ConsoleTab>('comment')
  const [sortOrder, setSortOrder] = useState<SortOrder>('desc')
  const [page, setPage] = useState(1)
  const [refreshNonce, setRefreshNonce] = useState(0)
  const [servicesNonce, setServicesNonce] = useState(0)
  const [isAddServiceOpen, setIsAddServiceOpen] = useState(false)
  const [confirmDeleteServiceId, setConfirmDeleteServiceId] = useState<string | null>(null)
  const [deletingServiceId, setDeletingServiceId] = useState<string | null>(null)
  const [deleteServiceError, setDeleteServiceError] = useState<string | null>(null)

  const [timelineState, setTimelineState] = useState<{
    key: string
    items: LeadTimelineItem[]
    total: number
    error: string | null
  }>({
    key: '',
    items: [],
    total: 0,
    error: null,
  })

  const [servicesState, setServicesState] = useState<{
    key: string
    items: LeadServiceItem[]
    total: number
    error: string | null
  }>({
    key: '',
    items: [],
    total: 0,
    error: null,
  })

  const entryType: TimelineEntryType = 'comment'

  const queryKey = useMemo(
    () =>
      JSON.stringify([lead.id, entryType, sortOrder, page, refreshNonce]),
    [lead.id, entryType, sortOrder, page, refreshNonce],
  )

  const servicesQueryKey = useMemo(
    () => JSON.stringify([lead.id, servicesNonce]),
    [lead.id, servicesNonce],
  )

  const isLoading = timelineState.key !== queryKey
  const error = timelineState.key === queryKey ? timelineState.error : null
  const isServicesLoading = activeTab === 'services' && servicesState.key !== servicesQueryKey
  const servicesError = servicesState.key === servicesQueryKey ? servicesState.error : null

  useEffect(() => {
    if (activeTab === 'services') return
    const controller = new AbortController()

    listLeadActivities(
      lead.id,
      {
        page,
        page_size: TIMELINE_PAGE_SIZE,
        entry_type: entryType,
        sort_order: sortOrder,
      },
      controller.signal,
    )
      .then((res) => {
        if (controller.signal.aborted) return
        setTimelineState({
          key: queryKey,
          items: res.items,
          total: res.total,
          error: null,
        })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err instanceof ApiError && err.status === 404) {
          onLeadNotFound?.(lead.id)
        }
        setTimelineState((prev) => ({
          key: queryKey,
          items: prev.items,
          total: prev.total,
          error: getErrorMessage(err, 'Unable to load activity feed.'),
        }))
      })

    return () => controller.abort()
  }, [activeTab, lead.id, entryType, sortOrder, page, queryKey, onLeadNotFound])

  useEffect(() => {
    if (activeTab !== 'services') return
    const controller = new AbortController()

    listLeadServices(lead.id, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        setServicesState({
          key: servicesQueryKey,
          items: res.items,
          total: res.total,
          error: null,
        })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err instanceof ApiError && err.status === 404) {
          onLeadNotFound?.(lead.id)
        }
        setServicesState((prev) => ({
          key: servicesQueryKey,
          items: prev.items,
          total: prev.total,
          error: getErrorMessage(err, 'Unable to load services & courses.'),
        }))
      })

    return () => controller.abort()
  }, [activeTab, lead.id, servicesQueryKey, onLeadNotFound])

  const leadName = lead.last_name ? `${lead.first_name} ${lead.last_name}` : lead.first_name
  const isOverdue = !lead.archived_at && isFollowUpOverdue(lead.next_follow_up)
  const totalPages = Math.max(1, Math.ceil(timelineState.total / TIMELINE_PAGE_SIZE))
  const canEdit = lead.current_user_permission !== 'VIEW'
  const isSystemAdmin = lead.current_user_permission === 'ADMIN'
  const isArchived = lead.archived_at !== null
  const isEnrolledLockedForMember = !isSystemAdmin && lead.status === 'Enrolled'
  const canModifyServices = canEdit && !isArchived && !isEnrolledLockedForMember

  function handleTabChange(nextTab: ConsoleTab) {
    setActiveTab(nextTab)
    setPage(1)
  }

  function handleSortToggle() {
    setSortOrder((prev) => (prev === 'desc' ? 'asc' : 'desc'))
    setPage(1)
  }

  function handleComposerSuccess({
    updatedLead,
    createdComment,
  }: {
    updatedLead?: Lead
    createdComment?: LeadTimelineItem
  }) {
    if (updatedLead) {
      onLeadUpdated(updatedLead)
    }
    if (createdComment) {
      if (activeTab === 'services') {
        setActiveTab('comment')
      }
      if (sortOrder === 'desc' && page === 1 && activeTab === 'comment') {
        setTimelineState((prev) => ({
          ...prev,
          items: [createdComment, ...prev.items.filter((item) => item.id !== createdComment.id)],
          total: prev.total + 1,
          error: null,
        }))
      }
    }
    setPage(1)
    setRefreshNonce((n) => n + 1)
  }

  function handleServiceAdded(created: LeadServiceItem) {
    setServicesState((prev) => ({
      key: servicesQueryKey,
      items: [created, ...prev.items.filter((item) => item.id !== created.id)],
      total: prev.total + 1,
      error: null,
    }))
    setServicesNonce((n) => n + 1)
    setRefreshNonce((n) => n + 1)
    onServiceAdded?.()
  }

  async function handleConfirmDeleteService(serviceId: string) {
    if (deletingServiceId || !canModifyServices) return
    setDeleteServiceError(null)
    setDeletingServiceId(serviceId)
    try {
      await deleteLeadService(lead.id, serviceId)
      setConfirmDeleteServiceId(null)
      setServicesState((prev) => ({
        key: servicesQueryKey,
        items: prev.items.filter((item) => item.id !== serviceId),
        total: Math.max(0, prev.total - 1),
        error: null,
      }))
      setServicesNonce((n) => n + 1)
      setRefreshNonce((n) => n + 1)
      onServiceAdded?.()
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        onLeadNotFound?.(lead.id)
      }
      setDeleteServiceError(getErrorMessage(err, 'Failed to remove service or product.'))
    } finally {
      setDeletingServiceId(null)
    }
  }

  return (
    <main
      aria-label="Lead Activity and Follow-Up Workspace"
      className="te-pane te-pane-console flex-1 min-w-0 lg:min-w-[320px] xl:min-w-[360px] flex flex-col min-h-0 bg-[#F6F7F8]"
    >
      <div className="te-pane-header bg-white border-b border-[#E5E7EB] px-4 xl:px-5 py-3 flex flex-wrap items-center justify-between gap-2.5 shrink-0">
        {!compactHeader && (
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-[17px] font-semibold tracking-[-0.02em] text-[#111827] truncate">
                {leadName}
              </h1>
              <StatusBadge status={lead.status} />
              {lead.current_user_permission && (
                <PermissionBadge permission={lead.current_user_permission} />
              )}
              {lead.archived_at && (
                <span className="rounded-md border border-[#E5E7EB] bg-[#F3F4F6] px-2 py-0.5 text-[11px] font-medium text-[#4B5563]">
                  Archived
                </span>
              )}
            </div>
            <p className="mt-1 text-[12.5px] text-[#4B5563]">
              Owner: {ownerName}
              {' · '}
              <span className={isOverdue ? 'font-semibold text-[#B91C1C]' : ''}>
                Next Follow-Up:{' '}
                {lead.next_follow_up ? formatDisplayDateTime(lead.next_follow_up) : 'Unscheduled'}
              </span>
            </p>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1.5 min-w-0 max-w-full">
          {onOpenDetailsDrawer && (
            <button
              type="button"
              onClick={onOpenDetailsDrawer}
              className="te-btn inline-flex items-center gap-1.5 rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1.5 text-[12px] font-semibold text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer"
            >
              <PanelRightIcon className="h-3.5 w-3.5 text-[#4B5563]" />
              Details
            </button>
          )}
          <div
            role="group"
            aria-label="Workspace sections"
            className="inline-flex flex-wrap items-center rounded-lg border border-[#E5E7EB] bg-[#F6F7F8] p-0.5 gap-0.5"
          >
            {CONSOLE_TAB_OPTIONS.map((option) => {
              const active = activeTab === option.value
              const TabIcon = option.Icon
              return (
                <button
                  key={option.value}
                  type="button"
                  aria-pressed={active}
                  onClick={() => handleTabChange(option.value)}
                  className={`te-btn inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-[12px] font-medium transition-all cursor-pointer whitespace-nowrap ${
                    active
                      ? 'te-tab-active bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] text-white shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95'
                      : 'text-[#4B5563] hover:text-[#111827] hover:bg-white/70'
                  }`}
                >
                  <TabIcon
                    className={`h-3.5 w-3.5 shrink-0 ${
                      active ? 'text-white' : 'text-[#6B7280]'
                    }`}
                  />
                  <span>{option.label}</span>
                </button>
              )
            })}
          </div>

          {activeTab !== 'services' && (
            <button
              type="button"
              onClick={handleSortToggle}
              className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1.5 text-[12px] font-medium text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] transition-colors cursor-pointer whitespace-nowrap"
            >
              {sortOrder === 'desc' ? 'Newest first' : 'Oldest first'}
            </button>
          )}

          <button
            type="button"
            onClick={() =>
              activeTab === 'services'
                ? setServicesNonce((n) => n + 1)
                : setRefreshNonce((n) => n + 1)
            }
            aria-label={activeTab === 'services' ? 'Refresh services' : 'Refresh timeline'}
            title={activeTab === 'services' ? 'Refresh services' : 'Refresh timeline'}
            className="te-btn rounded-lg border border-[#E5E7EB] bg-white p-1.5 text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] transition-colors cursor-pointer"
          >
            <RefreshIcon
              className={`h-3.5 w-3.5 ${
                (activeTab === 'services' ? isServicesLoading : isLoading) ? 'animate-spin' : ''
              }`}
            />
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto te-scroll-pane px-4 sm:px-5 py-4 space-y-2.5">
        {activeTab === 'services' ? (
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <h2 className="text-[13.5px] font-semibold text-[#111827]">
                  Services &amp; Courses
                </h2>
                <span className="rounded-full border border-[#E5E7EB] bg-white px-2 py-0.5 text-[11px] font-semibold tabular-nums text-[#4B5563]">
                  {servicesState.total}
                </span>
              </div>

              {canModifyServices ? (
                <button
                  type="button"
                  onClick={() => setIsAddServiceOpen(true)}
                  aria-label="Add services or products"
                  title="Add services or products"
                  className="te-btn te-btn-accent h-8 w-8 rounded-full flex items-center justify-center bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 text-white transition-all cursor-pointer shrink-0"
                >
                  <PlusIcon className="h-4 w-4" />
                </button>
              ) : isEnrolledLockedForMember ? (
                <span className="inline-flex items-center gap-1 rounded-full border border-[#FDE68A] bg-[#FFFBEB] px-2.5 py-1 text-[11px] font-medium text-[#92400E]">
                  <LockIcon className="h-3 w-3 shrink-0" />
                  Locked (Admin only)
                </span>
              ) : null}
            </div>

            {isServicesLoading && servicesState.items.length === 0 ? (
              <div
                className="rounded-xl border border-[#E5E7EB] bg-white p-4 space-y-2.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)] animate-pulse"
                aria-busy="true"
                aria-label="Loading services"
              >
                {Array.from({ length: 3 }).map((_, idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between gap-4 py-2 border-b last:border-b-0 border-[#EEF1F4]"
                  >
                    <div className="h-3.5 w-1/3 rounded bg-[#EEF1F4]" />
                    <div className="h-3 w-1/4 rounded bg-[#EEF1F4]" />
                  </div>
                ))}
              </div>
            ) : servicesError && servicesState.items.length === 0 ? (
              <EmptyState
                title="Could not load services"
                description={servicesError}
                actionLabel="Retry"
                onAction={() => setServicesNonce((n) => n + 1)}
              />
            ) : servicesState.items.length === 0 ? (
              <EmptyState
                title="No services or courses yet"
                description={
                  canModifyServices
                    ? 'Click the + button above to add a service, course, or product for this lead.'
                    : 'No services or products have been assigned to this lead yet.'
                }
              />
            ) : (
              <div className="space-y-2.5">
                {servicesError && (
                  <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12px] text-[#B91C1C] flex items-center justify-between gap-2">
                    <span>{servicesError}</span>
                    <button
                      type="button"
                      onClick={() => setServicesNonce((n) => n + 1)}
                      className="font-semibold underline cursor-pointer"
                    >
                      Retry
                    </button>
                  </div>
                )}

                {deleteServiceError && (
                  <div
                    role="status"
                    aria-live="polite"
                    className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12px] text-[#B91C1C]"
                  >
                    {deleteServiceError}
                  </div>
                )}

                <div className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white shadow-[0_1px_2px_rgba(17,24,39,0.03)] overflow-hidden">
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-left">
                      <thead>
                        <tr className="border-b border-[#E5E7EB] bg-[#F8FAFC]">
                          <th
                            scope="col"
                            className="px-3.5 py-2.5 text-[11px] font-semibold uppercase tracking-[0.05em] text-[#4B5563]"
                          >
                            Service / Course
                          </th>
                          <th
                            scope="col"
                            className="px-3 py-2.5 text-[11px] font-semibold uppercase tracking-[0.05em] text-[#4B5563] whitespace-nowrap"
                          >
                            Added By
                          </th>
                          <th
                            scope="col"
                            className="px-3 py-2.5 text-[11px] font-semibold uppercase tracking-[0.05em] text-[#4B5563] whitespace-nowrap"
                          >
                            Date
                          </th>
                          <th
                            scope="col"
                            className="px-3.5 py-2.5 text-[11px] font-semibold uppercase tracking-[0.05em] text-[#4B5563] text-right whitespace-nowrap"
                          >
                            Action
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#EEF1F4]">
                        {servicesState.items.map((svc, idx) => {
                          const isConfirmingDelete = confirmDeleteServiceId === svc.id
                          const isDeleting = deletingServiceId === svc.id
                          return (
                            <Fragment key={svc.id}>
                              <tr className="hover:bg-[#F8FAFC] transition-colors">
                                <td className="px-3.5 py-3 align-middle">
                                  <div className="flex items-center gap-2.5 min-w-[140px]">
                                    <span
                                      className="inline-flex h-6 w-6 items-center justify-center rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] text-[#0A66FF] shrink-0"
                                      aria-hidden="true"
                                    >
                                      <LayersIcon className="h-3.5 w-3.5" />
                                    </span>
                                    <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                                      <span className="text-[13px] font-semibold text-[#111827] break-words">
                                        {svc.service_name}
                                      </span>
                                      {idx === 0 && (
                                        <span className="inline-flex items-center rounded-md border border-[#BFDBFE] bg-[#EFF6FF] px-1.5 py-0.5 text-[10.5px] font-semibold text-[#0A66FF] whitespace-nowrap">
                                          Latest
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                </td>
                                <td className="px-3 py-3 align-middle text-[12.5px] text-[#4B5563] whitespace-nowrap">
                                  {svc.added_by_name ?? '—'}
                                </td>
                                <td className="px-3 py-3 align-middle text-[12px] tabular-nums text-[#6B7280] whitespace-nowrap">
                                  {formatDisplayDateTime(svc.created_at)}
                                </td>
                                <td className="px-3.5 py-3 align-middle text-right whitespace-nowrap">
                                  {canModifyServices ? (
                                    !isConfirmingDelete ? (
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setDeleteServiceError(null)
                                          setConfirmDeleteServiceId(svc.id)
                                        }}
                                        disabled={deletingServiceId !== null}
                                        aria-label={`Remove ${svc.service_name}`}
                                        title="Remove service"
                                        className="te-btn inline-flex items-center justify-center rounded-lg border border-transparent p-1.5 text-[#6B7280] hover:border-[#FECACA] hover:bg-[#FEF2F2] hover:text-[#B91C1C] disabled:opacity-50 transition-colors cursor-pointer"
                                      >
                                        <TrashIcon className="h-3.5 w-3.5" />
                                      </button>
                                    ) : (
                                      <span className="text-[11px] font-medium text-[#B91C1C]">
                                        Confirm
                                      </span>
                                    )
                                  ) : (
                                    <span className="text-[12px] text-[#9CA3AF]">—</span>
                                  )}
                                </td>
                              </tr>

                              {isConfirmingDelete && (
                                <tr>
                                  <td colSpan={4} className="bg-[#FEF2F2] px-3.5 py-2.5">
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                      <span className="text-[12px] font-medium text-[#991B1B]">
                                        Remove &ldquo;{svc.service_name}&rdquo; from this lead?
                                      </span>
                                      <div className="flex items-center gap-1.5 shrink-0">
                                        <button
                                          type="button"
                                          disabled={isDeleting}
                                          onClick={() => {
                                            setDeleteServiceError(null)
                                            setConfirmDeleteServiceId(null)
                                          }}
                                          className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1 text-[11.5px] font-medium text-[#111827] hover:bg-[#F8FAFC] cursor-pointer"
                                        >
                                          Cancel
                                        </button>
                                        <button
                                          type="button"
                                          disabled={isDeleting}
                                          onClick={() => void handleConfirmDeleteService(svc.id)}
                                          className="te-btn rounded-lg bg-[#DC2626] hover:bg-[#B91C1C] px-2.5 py-1 text-[11.5px] font-semibold text-white disabled:opacity-60 cursor-pointer"
                                        >
                                          {isDeleting ? 'Removing...' : 'Confirm Remove'}
                                        </button>
                                      </div>
                                    </div>
                                  </td>
                                </tr>
                              )}
                            </Fragment>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}
          </div>
        ) : isLoading && timelineState.items.length === 0 ? (
          <div className="space-y-2.5" aria-busy="true" aria-label="Loading activity timeline">
            {Array.from({ length: 4 }).map((_, idx) => (
              <div
                key={idx}
                className="rounded-xl border border-[#E5E7EB] bg-white p-4 space-y-2 shadow-[0_1px_2px_rgba(17,24,39,0.03)] animate-pulse"
              >
                <div className="h-3.5 w-1/3 rounded bg-[#EEF1F4]" />
                <div className="h-3 w-3/4 rounded bg-[#EEF1F4]" />
              </div>
            ))}
          </div>
        ) : error && timelineState.items.length === 0 ? (
          <EmptyState
            title="Could not load timeline"
            description={error}
            actionLabel="Retry"
            onAction={() => setRefreshNonce((n) => n + 1)}
          />
        ) : timelineState.items.length === 0 ? (
          <EmptyState
            title="No comments yet"
            description="Comments and notes for this lead will appear here chronologically."
          />
        ) : (
          <>
            {error && (
              <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12px] text-[#B91C1C] flex items-center justify-between gap-2">
                <span>{error}</span>
                <button
                  type="button"
                  onClick={() => setRefreshNonce((n) => n + 1)}
                  className="font-semibold underline cursor-pointer"
                >
                  Retry
                </button>
              </div>
            )}

            {timelineState.items
              .filter((item) => item.kind === 'comment')
              .map((item) => (
                <article
                  key={`comment-${item.id}`}
                  className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white px-4 py-3 shadow-[0_1px_2px_rgba(17,24,39,0.03)]"
                >
                  <div className="flex items-center justify-between gap-2 mb-1.5">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className="inline-flex h-6 w-6 items-center justify-center rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] text-[#0A66FF] shrink-0"
                        aria-hidden="true"
                      >
                        <CommentIcon className="h-3.5 w-3.5" />
                      </span>
                      <span className="text-[13px] font-semibold text-[#111827] truncate">
                        {item.actor_name ?? 'Deleted User'}
                      </span>
                      <span className="rounded-md border border-[#BFDBFE] bg-[#EFF6FF] px-1.5 py-0.5 text-[10.5px] font-semibold text-[#0A66FF]">
                        Comment
                      </span>
                    </div>
                    <time
                      dateTime={item.created_at}
                      className="text-[11.5px] tabular-nums text-[#6B7280] shrink-0"
                    >
                      {formatDisplayDateTime(item.created_at)}
                    </time>
                  </div>
                  <p className="text-[13.5px] leading-relaxed whitespace-pre-wrap break-words text-[#1F2937]">
                    {item.content}
                  </p>
                </article>
              ))}

            {totalPages > 1 && (
              <div className="pt-2 flex items-center justify-between text-[12px] text-[#4B5563]">
                <span className="tabular-nums">
                  Page {page} of {totalPages} ({timelineState.total} entries)
                </span>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    disabled={page <= 1 || isLoading}
                    aria-label="Previous timeline page"
                    className="te-btn rounded-lg border border-[#E5E7EB] bg-white p-1.5 text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] disabled:opacity-40 cursor-pointer disabled:cursor-default transition-colors"
                  >
                    <ChevronLeftIcon className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    disabled={page >= totalPages || isLoading}
                    aria-label="Next timeline page"
                    className="te-btn rounded-lg border border-[#E5E7EB] bg-white p-1.5 text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] disabled:opacity-40 cursor-pointer disabled:cursor-default transition-colors"
                  >
                    <ChevronRightIcon className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      <div className="te-composer-shell shrink-0 bg-white">
        <LeadActionComposer
          key={lead.id}
          lead={lead}
          onSuccess={handleComposerSuccess}
          onLeadNotFound={onLeadNotFound}
        />
      </div>
      <AddServiceModal
        open={isAddServiceOpen}
        leadId={lead.id}
        leadName={leadName}
        serviceTypeSuggestions={serviceTypeSuggestions}
        onClose={() => setIsAddServiceOpen(false)}
        onAdded={handleServiceAdded}
        onLeadNotFound={onLeadNotFound}
      />
    </main>
  )
}
