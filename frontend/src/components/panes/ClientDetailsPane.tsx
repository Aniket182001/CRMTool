import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { ApiError } from '../../api/client'
import {
  addCourseToCatalog,
  archiveLead,
  listLeadServices,
  restoreLead,
  updateLead,
} from '../../api/leads'
import {
  LEAD_OCCUPATIONS,
  LEAD_SERVICE_TYPES,
  type Lead,
  type LeadOccupation,
  type LeadServiceItem,
  type LeadUpdate,
} from '../../types/lead'
import type { TemplateChannel } from '../../types/template'
import { formatDisplayDateTime, isFollowUpOverdue } from '../../utils/datetime'
import {
  buildLeadUpdateDiff,
  findMatchingCatalogCourse,
  getCompanyFieldLabel,
  getLeadDegreeFieldDisplay,
  isLegacyServiceType,
  isStudentOccupation,
  isWorkOccupation,
} from '../../utils/diff'
import { getErrorMessage } from '../../utils/errors'
import { formatPaymentAmount, getPaymentStatusLabel } from '../../utils/payment'
import { EmptyState } from '../common/EmptyState'
import {
  ArchiveIcon,
  CloseIcon,
  EditIcon,
  LockIcon,
  MailIcon,
  RestoreIcon,
  ShareIcon,
  TransferIcon,
  WhatsAppIcon,
} from '../common/Icons'
import { LeadSourceInput } from '../common/LeadSourceInput'
import { SearchableCourseInput } from '../common/SearchableCourseInput'
import { PermissionBadge } from '../common/StatusBadge'
import { MessageComposerModal, type MessageSentInfo } from '../modals/MessageComposerModal'
import { type PaymentConfirmPayload, PaymentTrackingModal } from '../modals/PaymentTrackingModal'

interface ClientDetailsPaneProps {
  lead: Lead | null
  memberNameById: Record<string, string>
  membersError?: string | null
  servicesRefreshNonce?: number
  onRetryMembers?: () => void
  courseSuggestions?: string[]
  sourceSuggestions?: string[]
  onCourseAdded?: (createdName: string) => void
  onLeadUpdated: (updated: Lead) => void
  onLeadArchivedOrRestored: (updated: Lead, action: 'archive' | 'restore') => void
  onLeadNotFound?: (leadId: string) => void
  onOpenShareModal: () => void
  onOpenTransferModal: () => void
  variant?: 'sidebar' | 'drawer' | 'panel'
  onCloseDrawer?: () => void
}

function hasContactValue(value: string | null | undefined): value is string {
  const trimmed = value?.trim()
  return Boolean(trimmed && trimmed !== '—')
}

function DetailRow({
  label,
  value,
  badge,
  highlightError = false,
}: {
  label: string
  value: string | null | undefined
  badge?: ReactNode
  highlightError?: boolean
}) {
  const display = value && value.trim() ? value : '—'
  return (
    <div className="grid grid-cols-[100px_1fr] gap-2 py-1.5 text-[12.5px] items-start">
      <dt className="font-medium shrink-0 text-[#4B5563]">{label}</dt>
      <dd
        className={`min-w-0 break-words ${
          highlightError
            ? 'font-semibold text-[#B91C1C]'
            : display === '—'
              ? 'text-[#6B7280]'
              : 'font-medium text-[#111827]'
        }`}
      >
        <span className="break-words">{display}</span>
        {badge ? (
          <span className="inline-flex items-center gap-1 align-middle ml-1.5">{badge}</span>
        ) : null}
      </dd>
    </div>
  )
}

function SectionHeading({ children }: { children: string }) {
  return (
    <h3 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#4B5563] pb-2 mb-1.5 border-b border-[#EEF1F4]">
      {children}
    </h3>
  )
}

interface EditDraft {
  first_name: string
  last_name: string
  email: string
  phone_1: string
  phone_2: string
  occupation: LeadOccupation | ''
  degree_field: string
  course: string
  company_institute: string
  role: string
  service_type: string
  service_name: string
  source_project: string
  city: string
  state: string
  country: string
  address: string
  postal_code: string
}

function toEditDraft(lead: Lead): EditDraft {
  return {
    first_name: lead.first_name,
    last_name: lead.last_name ?? '',
    email: lead.email ?? '',
    phone_1: lead.phone_1,
    phone_2: lead.phone_2 ?? '',
    occupation: lead.occupation ?? '',
    degree_field: getLeadDegreeFieldDisplay(lead),
    course:
      lead.service_type === 'Training' || isLegacyServiceType(lead.service_type)
        ? (lead.course ?? '')
        : '',
    company_institute: lead.company_institute ?? '',
    role: lead.role ?? '',
    service_type: lead.service_type ?? '',
    service_name: lead.service_name ?? '',
    source_project: lead.source_project ?? '',
    city: lead.city ?? '',
    state: lead.state ?? '',
    country: lead.country ?? '',
    address: lead.address ?? '',
    postal_code: lead.postal_code ?? '',
  }
}

function EditField({
  id,
  name,
  label,
  value,
  onChange,
  disabled = false,
  required = false,
  type = 'text',
  hint,
  locked = false,
}: {
  id: string
  name: string
  label: string
  value: string
  onChange: (next: string) => void
  disabled?: boolean
  required?: boolean
  type?: 'text' | 'email' | 'tel'
  hint?: string
  locked?: boolean
}) {
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between gap-1">
        <label htmlFor={id} className="text-[11.5px] font-medium text-[#4B5563]">
          {label}
          {required && <span className="text-[#DC2626] ml-0.5">*</span>}
        </label>
        {locked && (
          <span
            title={hint ?? 'Only admins of the system can modify phone numbers'}
            className="inline-flex items-center gap-1 text-[10.5px] text-[#6B7280]"
          >
            <LockIcon className="h-3 w-3" />
            Admin only
          </span>
        )}
      </div>
      <input
        id={id}
        name={name}
        type={type}
        value={value}
        required={required}
        disabled={disabled}
        title={locked ? hint : undefined}
        onChange={(e) => onChange(e.target.value)}
        className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-2.5 py-1.5 text-[12.5px] text-[#111827] transition-colors disabled:bg-[#F3F4F6] disabled:text-[#6B7280] disabled:cursor-not-allowed"
      />
    </div>
  )
}

function LeadEditForm({
  lead,
  isAdmin,
  courseSuggestions,
  sourceSuggestions,
  onCourseAdded,
  onCancel,
  onSaved,
  onLeadNotFound,
}: {
  lead: Lead
  isAdmin: boolean
  courseSuggestions: string[]
  sourceSuggestions: string[]
  onCourseAdded?: (createdName: string) => void
  onCancel: () => void
  onSaved: (updated: Lead) => void
  onLeadNotFound?: (leadId: string) => void
}) {
  const [draft, setDraft] = useState<EditDraft>(() => toEditDraft(lead))
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const hasLegacyService = isLegacyServiceType(lead.service_type)
  const showStudentFields =
    isStudentOccupation(draft.occupation) ||
    (!draft.occupation && Boolean(draft.degree_field.trim() || draft.company_institute.trim()))
  const showWorkFields = isWorkOccupation(draft.occupation)
  const preserveExistingCourse =
    Boolean(lead.course?.trim()) &&
    (draft.service_type === lead.service_type || isLegacyServiceType(draft.service_type))
  const showCourseForTraining = draft.service_type === 'Training'
  const showServiceNameForCorporate = draft.service_type === 'Corporate'

  function updateField<K extends keyof EditDraft>(key: K, value: EditDraft[K]) {
    setDraft((prev) => ({ ...prev, [key]: value }))
    if (error) setError(null)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSaving) return
    setError(null)

    if (!draft.first_name.trim()) {
      setError('First name is required.')
      return
    }
    if (isAdmin && !draft.phone_1.trim()) {
      setError('Phone 1 is required.')
      return
    }

    let resolvedCourse =
      showCourseForTraining || preserveExistingCourse ? draft.course : ''
    if (showCourseForTraining && resolvedCourse.trim() !== '') {
      const matched = findMatchingCatalogCourse(resolvedCourse, courseSuggestions, lead.course)
      if (matched) {
        resolvedCourse = matched
      } else if (!isAdmin) {
        setError('Please select an existing course from the Course Name list. Only admins can add new courses.')
        return
      }
    }

    const normalizedDraft: EditDraft = {
      ...draft,
      course:
        showCourseForTraining || preserveExistingCourse
          ? resolvedCourse
          : (lead.course ?? ''),
      degree_field: showStudentFields ? draft.degree_field : '',
      company_institute: showStudentFields || showWorkFields ? draft.company_institute : '',
      role: showWorkFields ? draft.role : '',
      service_name: showServiceNameForCorporate ? draft.service_name : '',
    }

    const payload: LeadUpdate = buildLeadUpdateDiff(lead, normalizedDraft, isAdmin)
    if (Object.keys(payload).length === 0) {
      onCancel()
      return
    }

    setIsSaving(true)
    try {
      if (showCourseForTraining && payload.course && isAdmin) {
        const matched = findMatchingCatalogCourse(payload.course, courseSuggestions, lead.course)
        if (!matched) {
          const added = await addCourseToCatalog(payload.course.replace(/\s+/g, ' '))
          payload.course = added.name
          onCourseAdded?.(added.name)
        }
      }
      const updated = await updateLead(lead.id, payload)
      onSaved(updated)
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        onLeadNotFound?.(lead.id)
      }
      setError(getErrorMessage(err, 'Failed to save lead details.'))
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <form
      onSubmit={(e) => void handleSubmit(e)}
      aria-label="Edit client details"
      className="flex-1 min-h-0 flex flex-col"
    >
      <div className="flex-1 overflow-y-auto te-scroll-pane p-3 space-y-2.5">
        {error && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12px] text-[#B91C1C]"
          >
            {error}
          </div>
        )}

        <div className="rounded-xl border border-[#E5E7EB] bg-white p-3.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)] space-y-2.5">
          <SectionHeading>Contact</SectionHeading>
          <div className="flex items-center justify-between gap-2 rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-2.5 py-1.5 text-[12px]">
            <span className="font-medium text-[#4B5563]">Lead ID</span>
            <span className="font-mono font-semibold tabular-nums text-[#111827]">
              {lead.lead_code ?? lead.id}
            </span>
          </div>
          <EditField
            id="edit-first-name"
            name="first_name"
            label="First Name"
            required
            value={draft.first_name}
            onChange={(v) => updateField('first_name', v)}
            disabled={isSaving}
          />
          <EditField
            id="edit-last-name"
            name="last_name"
            label="Last Name"
            value={draft.last_name}
            onChange={(v) => updateField('last_name', v)}
            disabled={isSaving}
          />
          <EditField
            id="edit-email"
            name="email"
            type="email"
            label="Email id"
            value={draft.email}
            onChange={(v) => updateField('email', v)}
            disabled={isSaving}
          />
          <EditField
            id="edit-phone-1"
            name="phone_1"
            type="tel"
            label="Phone 1"
            required={isAdmin}
            value={draft.phone_1}
            onChange={(v) => updateField('phone_1', v)}
            disabled={isSaving || !isAdmin}
            locked={!isAdmin}
            hint="Only admins of the system can modify phone numbers"
          />
          <EditField
            id="edit-phone-2"
            name="phone_2"
            type="tel"
            label="Phone 2"
            value={draft.phone_2}
            onChange={(v) => updateField('phone_2', v)}
            disabled={isSaving || !isAdmin}
            locked={!isAdmin}
            hint="Only admins of the system can modify phone numbers"
          />
        </div>

        <div className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white p-3.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)] space-y-2.5">
          <SectionHeading>Programs &amp; Services</SectionHeading>
          <div className="space-y-1">
            <label htmlFor="edit-service-type" className="text-[11.5px] font-medium text-[#4B5563]">
              Service Type
            </label>
            <select
              id="edit-service-type"
              name="service_type"
              value={draft.service_type}
              onChange={(e) => updateField('service_type', e.target.value)}
              disabled={isSaving}
              className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-2.5 py-1.5 text-[12.5px] text-[#111827] transition-colors disabled:bg-[#F3F4F6] disabled:text-[#6B7280] disabled:cursor-not-allowed"
            >
              <option value="">Select service type</option>
              {LEAD_SERVICE_TYPES.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
              {hasLegacyService && lead.service_type && (
                <option value={lead.service_type}>
                  {lead.service_type} (legacy)
                </option>
              )}
            </select>
          </div>

          {showCourseForTraining && (
            <div className="space-y-1">
              <label htmlFor="edit-training-course" className="text-[11.5px] font-medium text-[#4B5563]">
                Course Name
              </label>
              <SearchableCourseInput
                id="edit-training-course"
                name="course"
                value={draft.course}
                onChange={(v) => updateField('course', v)}
                courses={courseSuggestions}
                preservedCourse={lead.course}
                canAddCourse={isAdmin}
                onCourseAdded={onCourseAdded}
                disabled={isSaving}
                placeholder="Search or select course name"
                inputClassName="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-2.5 py-1.5 text-[12.5px] text-[#111827] transition-colors disabled:bg-[#F3F4F6] disabled:text-[#6B7280] disabled:cursor-not-allowed"
              />
            </div>
          )}

          {showServiceNameForCorporate && (
            <EditField
              id="edit-service-name"
              name="service_name"
              label="Service Name"
              value={draft.service_name}
              onChange={(v) => updateField('service_name', v)}
              disabled={isSaving}
            />
          )}

          {!showStudentFields && !showCourseForTraining && draft.course.trim() !== '' && (
            <EditField
              id="edit-preserved-course"
              name="course"
              label="Course Name"
              value={draft.course}
              onChange={(v) => updateField('course', v)}
              disabled={isSaving}
            />
          )}
        </div>

        <div className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white p-3.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)] space-y-2.5">
          <SectionHeading>Occupation</SectionHeading>
          <div className="space-y-1">
            <label htmlFor="edit-occupation" className="text-[11.5px] font-medium text-[#4B5563]">
              Occupation
            </label>
            <select
              id="edit-occupation"
              name="occupation"
              value={draft.occupation}
              onChange={(e) => updateField('occupation', e.target.value as LeadOccupation | '')}
              disabled={isSaving}
              className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-2.5 py-1.5 text-[12.5px] text-[#111827] transition-colors disabled:bg-[#F3F4F6] disabled:text-[#6B7280] disabled:cursor-not-allowed"
            >
              <option value="">Select occupation</option>
              {LEAD_OCCUPATIONS.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </div>

          {showStudentFields && (
            <>
              <EditField
                id="edit-degree-field"
                name="degree_field"
                label="Degree and Field of Study"
                value={draft.degree_field}
                onChange={(v) => updateField('degree_field', v)}
                disabled={isSaving}
              />
              <EditField
                id="edit-company"
                name="company_institute"
                label="Univ/Inst"
                value={draft.company_institute}
                onChange={(v) => updateField('company_institute', v)}
                disabled={isSaving}
              />
            </>
          )}

          {showWorkFields && (
            <>
              <EditField
                id="edit-company"
                name="company_institute"
                label={getCompanyFieldLabel(draft.occupation)}
                value={draft.company_institute}
                onChange={(v) => updateField('company_institute', v)}
                disabled={isSaving}
              />
              <EditField
                id="edit-role"
                name="role"
                label="Role"
                value={draft.role}
                onChange={(v) => updateField('role', v)}
                disabled={isSaving}
              />
            </>
          )}

          <div className="space-y-1">
            <label htmlFor="edit-source" className="text-[11.5px] font-medium text-[#4B5563]">
              Source
            </label>
            <LeadSourceInput
              id="edit-source"
              name="source_project"
              value={draft.source_project}
              onChange={(v) => updateField('source_project', v)}
              suggestions={sourceSuggestions}
              disabled={isSaving}
              placeholder="Select or enter lead source"
              inputClassName="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-2.5 py-1.5 text-[12.5px] text-[#111827] transition-colors disabled:bg-[#F3F4F6] disabled:text-[#6B7280] disabled:cursor-not-allowed"
            />
          </div>
        </div>

        <div className="rounded-xl border border-[#E5E7EB] bg-white p-3.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)] space-y-2.5">
          <SectionHeading>Location</SectionHeading>
          <EditField
            id="edit-city"
            name="city"
            label="City"
            value={draft.city}
            onChange={(v) => updateField('city', v)}
            disabled={isSaving}
          />
          <EditField
            id="edit-state"
            name="state"
            label="State"
            value={draft.state}
            onChange={(v) => updateField('state', v)}
            disabled={isSaving}
          />
          <EditField
            id="edit-country"
            name="country"
            label="Country"
            value={draft.country}
            onChange={(v) => updateField('country', v)}
            disabled={isSaving}
          />
          <div className="space-y-1">
            <label htmlFor="edit-address" className="text-[11.5px] font-medium text-[#4B5563]">
              Address
            </label>
            <textarea
              id="edit-address"
              name="address"
              rows={2}
              value={draft.address}
              onChange={(e) => updateField('address', e.target.value)}
              disabled={isSaving}
              className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-2.5 py-1.5 text-[12.5px] text-[#111827] resize-y transition-colors"
            />
          </div>
          <EditField
            id="edit-postal-code"
            name="postal_code"
            label="Pin"
            value={draft.postal_code}
            onChange={(v) => updateField('postal_code', v)}
            disabled={isSaving}
          />
        </div>
      </div>

      <div className="shrink-0 bg-white border-t border-[#E5E7EB] px-4 py-2.5 flex items-center justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          disabled={isSaving}
          className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-3 py-1.5 text-[12.5px] font-medium text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={isSaving}
          className="te-btn te-btn-accent rounded-lg px-3.5 py-1.5 text-[12.5px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-60 transition-all cursor-pointer"
        >
          {isSaving ? 'Saving...' : 'Save changes'}
        </button>
      </div>
    </form>
  )
}

export function ClientDetailsPane({
  lead,
  memberNameById,
  membersError,
  servicesRefreshNonce = 0,
  onRetryMembers,
  courseSuggestions = [],
  sourceSuggestions = [],
  onCourseAdded,
  onLeadUpdated,
  onLeadArchivedOrRestored,
  onLeadNotFound,
  onOpenShareModal,
  onOpenTransferModal,
  variant = 'sidebar',
  onCloseDrawer,
}: ClientDetailsPaneProps) {
  const [editingLeadKey, setEditingLeadKey] = useState<string | null>(null)
  const [confirmArchiveKey, setConfirmArchiveKey] = useState<string | null>(null)
  const [isLifecycleSubmitting, setIsLifecycleSubmitting] = useState(false)
  const [lifecycleError, setLifecycleError] = useState<string | null>(null)
  const [composerTarget, setComposerTarget] = useState<{
    channel: TemplateChannel
    targetContact: string
  } | null>(null)
  const [sentConfirmation, setSentConfirmation] = useState<
    (MessageSentInfo & { leadId: string }) | null
  >(null)
  const [isPaymentModalOpen, setIsPaymentModalOpen] = useState(false)
  const [isPaymentSaving, setIsPaymentSaving] = useState(false)
  const [paymentModalError, setPaymentModalError] = useState<string | null>(null)
  const [servicesState, setServicesState] = useState<{
    key: string
    items: LeadServiceItem[]
    error: string | null
  }>({
    key: '',
    items: [],
    error: null,
  })

  const servicesQueryKey = lead
    ? `${lead.id}:${lead.updated_at}:${servicesRefreshNonce}`
    : ''

  useEffect(() => {
    if (!lead) return
    const controller = new AbortController()
    const currentKey = servicesQueryKey

    listLeadServices(lead.id, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        setServicesState({ key: currentKey, items: res.items, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setServicesState((prev) => ({
          key: currentKey,
          items: prev.key.startsWith(`${lead.id}:`) ? prev.items : [],
          error: getErrorMessage(err, 'Unable to load assigned programs or services.'),
        }))
      })

    return () => controller.abort()
  }, [lead, servicesQueryKey])

  const isServicesLoading = Boolean(lead) && servicesState.key !== servicesQueryKey
  const assignedServices =
    lead && servicesState.key.startsWith(`${lead.id}:`) ? servicesState.items : []
  const assignedServicesError =
    servicesState.key === servicesQueryKey ? servicesState.error : null

  const containerClass =
    variant === 'sidebar'
      ? 'te-pane te-pane-details w-[276px] xl:w-[312px] shrink-0 bg-[#F6F7F8] border-l border-[#E5E7EB] flex flex-col min-h-0'
      : 'te-pane te-pane-details w-full flex-1 h-full bg-[#F6F7F8] flex flex-col min-h-0'

  if (!lead) {
    return (
      <aside aria-label="Client Details" className={`${containerClass} justify-center`}>
        <EmptyState
          title="No lead selected"
          description="Select a lead from the list to inspect contact, academic, location, and ownership details."
        />
      </aside>
    )
  }

  const leadStateKey = `${lead.id}:${lead.updated_at}`
  const isEditing = editingLeadKey === leadStateKey
  const isConfirmingArchive = confirmArchiveKey === leadStateKey

  const fullName = lead.last_name ? `${lead.first_name} ${lead.last_name}` : lead.first_name
  const resolvedOwner = memberNameById[lead.owner_id]
  const ownerDisplay = resolvedOwner ?? (membersError ? 'Owner unavailable' : lead.owner_id)

  const permission = lead.current_user_permission
  const isAdmin = permission === 'ADMIN'
  const isEnrolledLockedForMember = !isAdmin && lead.status === 'Enrolled'
  const canEditFields = permission !== 'VIEW' && !isEnrolledLockedForMember
  const canManageGovernance =
    (permission === 'ADMIN' || permission === 'OWNER') && !isEnrolledLockedForMember
  const overdue = !lead.archived_at && isFollowUpOverdue(lead.next_follow_up)

  const phoneLockBadge = !isAdmin ? (
    <span
      title="Only admins of the system can modify phone numbers"
      className="inline-flex items-center text-[#6B7280]"
    >
      <LockIcon className="h-3 w-3 shrink-0" />
    </span>
  ) : undefined

  function renderPhoneBadge(phone: string | null | undefined, label: string): ReactNode {
    const trimmed = hasContactValue(phone) ? phone.trim() : null
    if (!trimmed && !phoneLockBadge) return undefined
    return (
      <>
        {trimmed && (
          <button
            type="button"
            onClick={() => setComposerTarget({ channel: 'whatsapp', targetContact: trimmed })}
            aria-label={`Send WhatsApp message to ${label}`}
            title={`Send WhatsApp message to ${trimmed}`}
            className="te-btn te-contact-action-whatsapp inline-flex items-center justify-center rounded-full p-[3px] border border-[#BBF7D0] bg-[#ECFDF3] text-[#15803D] hover:bg-[#DCFCE7] hover:text-[#166534] transition-colors cursor-pointer"
          >
            <WhatsAppIcon className="h-3.5 w-3.5" />
          </button>
        )}
        {phoneLockBadge}
      </>
    )
  }

  async function handleArchiveOrRestore(action: 'archive' | 'restore') {
    if (!lead || isLifecycleSubmitting) return
    setLifecycleError(null)
    setIsLifecycleSubmitting(true)
    try {
      const updated =
        action === 'archive'
          ? await archiveLead(lead.id)
          : await restoreLead(lead.id)
      setConfirmArchiveKey(null)
      onLeadArchivedOrRestored(updated, action)
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        onLeadNotFound?.(lead.id)
      }
      setLifecycleError(
        getErrorMessage(
          err,
          action === 'archive' ? 'Failed to archive lead.' : 'Failed to restore lead.',
        ),
      )
    } finally {
      setIsLifecycleSubmitting(false)
    }
  }

  async function handleSavePaymentTracking(payload: PaymentConfirmPayload) {
    if (!lead || isPaymentSaving) return
    setPaymentModalError(null)
    setIsPaymentSaving(true)
    try {
      const updated = await updateLead(lead.id, payload)
      setIsPaymentModalOpen(false)
      onLeadUpdated(updated)
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setIsPaymentModalOpen(false)
        onLeadNotFound?.(lead.id)
        return
      }
      setPaymentModalError(getErrorMessage(err, 'Failed to update payment tracking.'))
    } finally {
      setIsPaymentSaving(false)
    }
  }

  return (
    <aside aria-label="Client Details" className={containerClass}>
      <div className="te-pane-header bg-white border-b border-[#E5E7EB] px-4 py-3.5 shrink-0 space-y-2 sticky top-0 z-10">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-[14px] font-semibold tracking-[-0.01em] text-[#111827]">
            Client Details
          </h2>
          <div className="flex items-center gap-1.5">
            {permission && <PermissionBadge permission={permission} />}
            {isEnrolledLockedForMember && (
              <span
                title="Enrolled leads are locked. Only admins of the system can edit or change status."
                className="inline-flex items-center gap-1 rounded-md border border-[#FDE68A] bg-[#FFFBEB] px-2 py-0.5 text-[11px] font-medium text-[#92400E]"
              >
                <LockIcon className="h-3 w-3 shrink-0" />
                Locked
              </span>
            )}
            {canEditFields && !isEditing && (
              <button
                type="button"
                onClick={() => {
                  setLifecycleError(null)
                  setConfirmArchiveKey(null)
                  setEditingLeadKey(leadStateKey)
                }}
                className="te-btn inline-flex items-center gap-1 rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1 text-[11.5px] font-medium text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer"
              >
                <EditIcon className="h-3 w-3 text-[#4B5563]" />
                Edit
              </button>
            )}
            {variant === 'drawer' && onCloseDrawer && (
              <button
                type="button"
                onClick={onCloseDrawer}
                aria-label="Close details drawer"
                className="te-btn rounded-lg p-1 text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] cursor-pointer"
              >
                <CloseIcon className="h-4 w-4" />
              </button>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[15px] font-semibold leading-snug text-[#111827]">
            {fullName}
          </span>
          {lead.archived_at && (
            <span className="rounded-md border border-[#E5E7EB] bg-[#F3F4F6] px-1.5 py-0.5 text-[11px] font-medium text-[#4B5563]">
              Archived
            </span>
          )}
        </div>

        {permission === 'VIEW' && (
          <div className="flex items-center gap-1.5 rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-2.5 py-1.5 text-[11.5px] text-[#4B5563]">
            <LockIcon className="h-3.5 w-3.5 shrink-0 text-[#6B7280]" />
            <span>Read-only access on this lead</span>
          </div>
        )}
        {isEnrolledLockedForMember && (
          <div className="flex items-center gap-1.5 rounded-lg border border-[#FDE68A] bg-[#FFFBEB] px-2.5 py-1.5 text-[11.5px] text-[#92400E]">
            <LockIcon className="h-3.5 w-3.5 shrink-0" />
            <span>Enrolled — locked for members (Admin edit only)</span>
          </div>
        )}
      </div>

      {isEditing && canEditFields ? (
        <LeadEditForm
          key={leadStateKey}
          lead={lead}
          isAdmin={isAdmin}
          courseSuggestions={courseSuggestions}
          sourceSuggestions={sourceSuggestions}
          onCourseAdded={onCourseAdded}
          onCancel={() => setEditingLeadKey(null)}
          onSaved={(updated) => {
            setEditingLeadKey(null)
            onLeadUpdated(updated)
          }}
          onLeadNotFound={onLeadNotFound}
        />
      ) : (
        <div className="flex-1 overflow-y-auto te-scroll-pane p-3 space-y-2.5">
          <section className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white p-3.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)]">
            <SectionHeading>Contact</SectionHeading>
            <dl className="divide-y divide-[#F3F5F7]">
              <DetailRow label="Lead ID" value={lead.lead_code ?? lead.id} />
              <DetailRow label="Name" value={fullName} />
              <DetailRow
                label="Email id"
                value={lead.email}
                badge={
                  hasContactValue(lead.email) ? (
                    <button
                      type="button"
                      onClick={() =>
                        setComposerTarget({
                          channel: 'email',
                          targetContact: lead.email!.trim(),
                        })
                      }
                      aria-label="Send email via Outlook"
                      title={`Send Outlook email to ${lead.email.trim()}`}
                      className="te-btn te-contact-action-mail inline-flex items-center justify-center rounded-full p-[3px] border border-[#BFDBFE] bg-[#EFF6FF] text-[#0A66FF] hover:bg-[#DBEAFE] hover:text-[#0052CC] transition-colors cursor-pointer"
                    >
                      <MailIcon className="h-3.5 w-3.5" />
                    </button>
                  ) : undefined
                }
              />
              <DetailRow
                label="Phone 1"
                value={lead.phone_1}
                badge={renderPhoneBadge(lead.phone_1, 'Phone 1')}
              />
              <DetailRow
                label="Phone 2"
                value={lead.phone_2}
                badge={renderPhoneBadge(lead.phone_2, 'Phone 2')}
              />
            </dl>
            {sentConfirmation && sentConfirmation.leadId === lead.id && (
              <div
                role="status"
                aria-live="polite"
                className="mt-2.5 flex items-center justify-between gap-2 rounded-lg border border-[#BBF7D0] bg-[#ECFDF3] px-2.5 py-1.5 text-[11.5px] text-[#166534]"
              >
                <span className="min-w-0 truncate">
                  {sentConfirmation.channel === 'whatsapp'
                    ? `Opened WhatsApp for ${sentConfirmation.targetContact}`
                    : `Opened Outlook for ${sentConfirmation.targetContact}`}
                </span>
                <div className="flex items-center gap-2 shrink-0">
                  <a
                    href={sentConfirmation.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="font-semibold underline hover:text-[#14532D]"
                  >
                    Open
                  </a>
                  <button
                    type="button"
                    aria-label="Dismiss confirmation"
                    onClick={() => setSentConfirmation(null)}
                    className="text-[#15803D] hover:text-[#14532D] cursor-pointer"
                  >
                    <CloseIcon className="h-3 w-3" />
                  </button>
                </div>
              </div>
            )}
          </section>

          <section
            aria-label="Programs and Services"
            className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white p-3.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)]"
          >
            <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-[#EEF1F4]">
              <h3 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#4B5563]">
                Programs &amp; Services
              </h3>
              <span className="rounded-md border border-[#E5E7EB] bg-[#F8FAFC] px-1.5 py-0.5 text-[10.5px] font-semibold text-[#4B5563] tabular-nums">
                {assignedServices.length}
              </span>
            </div>

            <dl className="divide-y divide-[#F3F5F7] mb-2.5">
              <DetailRow label="Service Type" value={lead.service_type} />
              {(lead.service_type === 'Corporate' || Boolean(lead.service_name)) && (
                <DetailRow label="Service Name" value={lead.service_name} />
              )}
              {(lead.service_type === 'Training' ||
                (Boolean(lead.course) && !getLeadDegreeFieldDisplay(lead))) && (
                <DetailRow label="Course Name" value={lead.course} />
              )}
            </dl>

            <p className="text-[10.5px] font-semibold uppercase tracking-[0.05em] text-[#6B7280] mb-1.5">
              Assigned Programs &amp; Services
            </p>

            {assignedServicesError ? (
              <p className="text-[12px] text-[#B91C1C]">{assignedServicesError}</p>
            ) : isServicesLoading && assignedServices.length === 0 ? (
              <p className="text-[12px] text-[#6B7280]">Loading programs &amp; services...</p>
            ) : assignedServices.length === 0 ? (
              <p className="text-[12px] text-[#6B7280]">
                No programs or services assigned yet.
              </p>
            ) : (
              <ul className="space-y-1.5">
                {assignedServices.map((svc) => (
                  <li
                    key={svc.id}
                    className="rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-2.5 py-1.5 text-[12.5px] font-medium text-[#111827] leading-snug break-words"
                  >
                    {svc.service_name}
                  </li>
                ))}
              </ul>
            )}
          </section>

          {isAdmin && (
            <section
              aria-label="Payment Tracking"
              className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white p-3.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)]"
            >
              <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-[#EEF1F4]">
                <h3 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#4B5563]">
                  Payment Tracking
                </h3>
                <button
                  type="button"
                  onClick={() => {
                    setPaymentModalError(null)
                    setIsPaymentModalOpen(true)
                  }}
                  className="te-btn inline-flex items-center gap-1 rounded-md border border-[#E5E7EB] bg-white px-2 py-0.5 text-[11px] font-medium text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer"
                >
                  <EditIcon className="h-2.5 w-2.5 text-[#4B5563]" />
                  {lead.payment_status ? 'Update' : 'Record'}
                </button>
              </div>
              <dl className="divide-y divide-[#F3F5F7]">
                <div className="py-1.5 flex items-center justify-between gap-3 text-[12.5px]">
                  <dt className="text-[#4B5563]">Payment Status</dt>
                  <dd>
                    <span
                      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                        lead.payment_status === 'FULL'
                          ? 'border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]'
                          : lead.payment_status === 'PARTIAL'
                            ? 'border-[#FDE68A] bg-[#FFFBEB] text-[#B45309]'
                            : 'border-[#E5E7EB] bg-[#F8FAFC] text-[#4B5563]'
                      }`}
                    >
                      {getPaymentStatusLabel(lead.payment_status)}
                    </span>
                  </dd>
                </div>
                <div className="py-1.5 flex items-center justify-between gap-3 text-[12.5px]">
                  <dt className="text-[#4B5563]">Paid</dt>
                  <dd className="font-semibold tabular-nums text-[#111827]">
                    {formatPaymentAmount(lead.payment_paid_amount)}
                  </dd>
                </div>
                <div className="py-1.5 flex items-center justify-between gap-3 text-[12.5px]">
                  <dt className="text-[#4B5563]">Remaining</dt>
                  <dd
                    className={`font-semibold tabular-nums ${
                      lead.payment_remaining_amount !== null && lead.payment_remaining_amount > 0
                        ? 'text-[#B45309]'
                        : lead.payment_status === 'FULL'
                          ? 'text-[#047857]'
                          : 'text-[#6B7280]'
                    }`}
                  >
                    {formatPaymentAmount(lead.payment_remaining_amount)}
                  </dd>
                </div>
                {lead.payment_total_amount !== null && (
                  <div className="py-1.5 flex items-center justify-between gap-3 text-[12.5px]">
                    <dt className="text-[#4B5563]">Total Fee</dt>
                    <dd className="font-semibold tabular-nums text-[#111827]">
                      {formatPaymentAmount(lead.payment_total_amount)}
                    </dd>
                  </div>
                )}
                {lead.payment_updated_at && (
                  <DetailRow
                    label="Last Updated"
                    value={formatDisplayDateTime(lead.payment_updated_at)}
                  />
                )}
              </dl>
            </section>
          )}

          <section className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white p-3.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)]">
            <SectionHeading>Occupation</SectionHeading>
            <dl className="divide-y divide-[#F3F5F7]">
              <DetailRow label="Occupation" value={lead.occupation} />
              {isStudentOccupation(lead.occupation) && (
                <>
                  <DetailRow label="Degree & Field" value={getLeadDegreeFieldDisplay(lead)} />
                  <DetailRow label="Univ/Inst" value={lead.company_institute} />
                </>
              )}
              {isWorkOccupation(lead.occupation) && (
                <>
                  <DetailRow
                    label={getCompanyFieldLabel(lead.occupation)}
                    value={lead.company_institute}
                  />
                  <DetailRow label="Role" value={lead.role} />
                  {getLeadDegreeFieldDisplay(lead) && (
                    <DetailRow label="Degree & Field" value={getLeadDegreeFieldDisplay(lead)} />
                  )}
                </>
              )}
              {!isStudentOccupation(lead.occupation) &&
                !isWorkOccupation(lead.occupation) &&
                (getLeadDegreeFieldDisplay(lead) || lead.company_institute || lead.role) && (
                  <>
                    {getLeadDegreeFieldDisplay(lead) && (
                      <DetailRow label="Degree & Field" value={getLeadDegreeFieldDisplay(lead)} />
                    )}
                    {lead.company_institute && (
                      <DetailRow label="Univ/Inst" value={lead.company_institute} />
                    )}
                    {lead.role && <DetailRow label="Role" value={lead.role} />}
                  </>
                )}
              <DetailRow label="Source" value={lead.source_project} />
            </dl>
          </section>

          <section className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white p-3.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)]">
            <SectionHeading>Location</SectionHeading>
            <dl className="divide-y divide-[#F3F5F7]">
              <DetailRow label="City" value={lead.city} />
              <DetailRow label="State" value={lead.state} />
              <DetailRow label="Country" value={lead.country} />
              <DetailRow label="Address" value={lead.address} />
              <DetailRow label="Pin" value={lead.postal_code} />
            </dl>
          </section>

          <section className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white p-3.5 shadow-[0_1px_2px_rgba(17,24,39,0.03)] space-y-3">
            <div>
              <SectionHeading>Access &amp; Ownership</SectionHeading>
              <dl className="divide-y divide-[#F3F5F7]">
                <DetailRow
                  label="Owner"
                  value={ownerDisplay}
                  badge={
                    !resolvedOwner && membersError && onRetryMembers ? (
                      <button
                        type="button"
                        onClick={onRetryMembers}
                        className="text-[11px] font-semibold text-[#0A66FF] hover:text-[#111827] underline cursor-pointer"
                      >
                        Retry
                      </button>
                    ) : undefined
                  }
                />
                <DetailRow
                  label="Next Follow-Up"
                  value={
                    lead.next_follow_up ? formatDisplayDateTime(lead.next_follow_up) : 'Unscheduled'
                  }
                  highlightError={overdue}
                />
                <DetailRow label="Created" value={formatDisplayDateTime(lead.created_at)} />
                <DetailRow label="Updated" value={formatDisplayDateTime(lead.updated_at)} />
                {lead.archived_at && (
                  <DetailRow label="Archived" value={formatDisplayDateTime(lead.archived_at)} />
                )}
              </dl>
            </div>

            {isEnrolledLockedForMember && (
              <div className="pt-2.5 border-t border-[#EEF1F4] flex items-start gap-2 text-[11.5px] text-[#92400E]">
                <LockIcon className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                <span>
                  Enrolled lead &mdash; editing, status changes, transfer, and archiving are locked
                  for members. Only admins can modify this lead.
                </span>
              </div>
            )}

            {canManageGovernance && (
              <div className="space-y-2 pt-2.5 border-t border-[#EEF1F4]">
                {lifecycleError && (
                  <div
                    role="status"
                    aria-live="polite"
                    className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-1.5 text-[11.5px] text-[#B91C1C]"
                  >
                    {lifecycleError}
                  </div>
                )}

                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={onOpenShareModal}
                    className="te-btn inline-flex items-center justify-center gap-1.5 rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1.5 text-[12px] font-medium text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer"
                  >
                    <ShareIcon className="h-3.5 w-3.5 text-[#4B5563]" />
                    Share
                  </button>
                  <button
                    type="button"
                    onClick={onOpenTransferModal}
                    className="te-btn inline-flex items-center justify-center gap-1.5 rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1.5 text-[12px] font-medium text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer"
                  >
                    <TransferIcon className="h-3.5 w-3.5 text-[#4B5563]" />
                    Transfer
                  </button>
                </div>

                {lead.archived_at ? (
                  <button
                    type="button"
                    disabled={isLifecycleSubmitting}
                    onClick={() => void handleArchiveOrRestore('restore')}
                    className="te-btn w-full inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-[12px] font-semibold bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 text-white disabled:opacity-60 transition-all cursor-pointer"
                  >
                    <RestoreIcon className="h-3.5 w-3.5" />
                    {isLifecycleSubmitting ? 'Restoring...' : 'Restore Lead'}
                  </button>
                ) : isConfirmingArchive ? (
                  <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] p-2.5 space-y-2">
                    <p className="text-[11.5px] font-medium text-[#991B1B]">
                      Archive this lead? Comments and active follow-ups will pause until restored.
                    </p>
                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        disabled={isLifecycleSubmitting}
                        onClick={() => setConfirmArchiveKey(null)}
                        className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1 text-[11.5px] font-medium text-[#111827] hover:bg-[#F8FAFC] cursor-pointer"
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        disabled={isLifecycleSubmitting}
                        onClick={() => void handleArchiveOrRestore('archive')}
                        className="te-btn rounded-lg bg-[#DC2626] hover:bg-[#B91C1C] px-2.5 py-1 text-[11.5px] font-semibold text-white disabled:opacity-60 cursor-pointer"
                      >
                        {isLifecycleSubmitting ? 'Archiving...' : 'Confirm Archive'}
                      </button>
                    </div>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => {
                      setLifecycleError(null)
                      setConfirmArchiveKey(leadStateKey)
                    }}
                    className="te-btn w-full inline-flex items-center justify-center gap-1.5 rounded-lg border border-[#FECACA] bg-white px-3 py-1.5 text-[12px] font-medium text-[#B91C1C] hover:bg-[#FEF2F2] transition-colors cursor-pointer"
                  >
                    <ArchiveIcon className="h-3.5 w-3.5" />
                    Archive Lead
                  </button>
                )}
              </div>
            )}
          </section>
        </div>
      )}

      <MessageComposerModal
        open={Boolean(composerTarget)}
        channel={composerTarget?.channel ?? 'whatsapp'}
        lead={lead}
        targetContact={composerTarget?.targetContact ?? ''}
        onClose={() => setComposerTarget(null)}
        onSent={(info) => setSentConfirmation({ leadId: lead.id, ...info })}
      />

      <PaymentTrackingModal
        open={isPaymentModalOpen}
        mode="update"
        leadName={fullName}
        initialStatus={lead.payment_status}
        initialPaidAmount={lead.payment_paid_amount}
        initialRemainingAmount={lead.payment_remaining_amount}
        isSubmitting={isPaymentSaving}
        externalError={paymentModalError}
        onClose={() => {
          if (!isPaymentSaving) {
            setIsPaymentModalOpen(false)
            setPaymentModalError(null)
          }
        }}
        onConfirm={handleSavePaymentTracking}
      />
    </aside>
  )
}
