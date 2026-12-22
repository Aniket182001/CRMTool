import { type FormEvent, useId, useState } from 'react'
import { createLead } from '../../api/leads'
import type { OrganizationMemberItem } from '../../types/auth'
import {
  LEAD_OCCUPATIONS,
  LEAD_STATUSES,
  type Lead,
  type LeadCreate,
  type LeadOccupation,
  type LeadPaymentStatus,
  type LeadStatus,
} from '../../types/lead'
import { localInputToUtcIso } from '../../utils/datetime'
import { getCompanyFieldLabel, isStudentOccupation, isWorkOccupation } from '../../utils/diff'
import { getErrorMessage } from '../../utils/errors'
import { validatePaymentInputs } from '../../utils/payment'
import { CloseIcon } from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'
import { ServiceTypeInput } from '../common/ServiceTypeInput'
import { PaymentFieldsSection } from './PaymentTrackingModal'

interface AddLeadModalProps {
  open: boolean
  organizationId: string
  isOrgAdmin: boolean
  currentUserId: string
  members: OrganizationMemberItem[]
  membersError?: string | null
  onRetryMembers?: () => void
  serviceTypeSuggestions?: string[]
  onClose: () => void
  onCreated: (created: Lead) => void
}

function optionalTrim(value: string): string | undefined {
  const trimmed = value.trim()
  return trimmed ? trimmed : undefined
}

function AddLeadModalBody({
  titleId,
  organizationId,
  isOrgAdmin,
  currentUserId,
  members,
  membersError,
  onRetryMembers,
  serviceTypeSuggestions = [],
  onClose,
  onCreated,
}: Omit<AddLeadModalProps, 'open'> & { titleId: string }) {
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [phone1, setPhone1] = useState('')
  const [phone2, setPhone2] = useState('')
  const [email, setEmail] = useState('')
  const [status, setStatus] = useState<LeadStatus>('New Leads')
  const [nextFollowUp, setNextFollowUp] = useState('')
  const [ownerId, setOwnerId] = useState(currentUserId)

  const [occupation, setOccupation] = useState<LeadOccupation | ''>('')
  const [course, setCourse] = useState('')
  const [specialization, setSpecialization] = useState('')
  const [companyInstitute, setCompanyInstitute] = useState('')
  const [role, setRole] = useState('')
  const [serviceType, setServiceType] = useState('')
  const [sourceProject, setSourceProject] = useState('')
  const [city, setCity] = useState('')
  const [stateVal, setStateVal] = useState('')
  const [country, setCountry] = useState('')
  const [postalCode, setPostalCode] = useState('')
  const [address, setAddress] = useState('')
  const [notes, setNotes] = useState('')
  const [paymentStatus, setPaymentStatus] = useState<LeadPaymentStatus>('FULL')
  const [paidAmountInput, setPaidAmountInput] = useState('')
  const [remainingAmountInput, setRemainingAmountInput] = useState('')

  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const showStudentFields = isStudentOccupation(occupation)
  const showWorkFields = isWorkOccupation(occupation)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSubmitting) return
    setError(null)

    if (!firstName.trim()) {
      setError('First name is required.')
      return
    }
    if (!phone1.trim()) {
      setError('Phone 1 is required.')
      return
    }

    const followUpIso = localInputToUtcIso(nextFollowUp)
    if (nextFollowUp.trim() !== '' && followUpIso === null) {
      setError('Please enter a valid follow-up date and time.')
      return
    }

    if (status === 'Enrolled' && !isOrgAdmin) {
      setError('Only organization admins can create a lead with Enrolled status.')
      return
    }

    let paymentFields: Pick<
      LeadCreate,
      'payment_status' | 'payment_paid_amount' | 'payment_remaining_amount'
    > = {}
    if (isOrgAdmin && status === 'Enrolled') {
      const paymentCheck = validatePaymentInputs(
        paymentStatus,
        paidAmountInput,
        remainingAmountInput,
      )
      if (!paymentCheck.valid) {
        setError(paymentCheck.error)
        return
      }
      paymentFields = {
        payment_status: paymentCheck.payment_status,
        payment_paid_amount: paymentCheck.payment_paid_amount,
        payment_remaining_amount: paymentCheck.payment_remaining_amount,
      }
    }

    const payload: LeadCreate = {
      first_name: firstName.trim(),
      last_name: optionalTrim(lastName),
      phone_1: phone1.trim(),
      phone_2: optionalTrim(phone2),
      email: optionalTrim(email),
      status,
      ...paymentFields,
      next_follow_up: followUpIso ?? undefined,
      owner_id: isOrgAdmin && ownerId ? ownerId : undefined,
      occupation: occupation || undefined,
      course: showStudentFields ? optionalTrim(course) : undefined,
      specialization: showStudentFields ? optionalTrim(specialization) : undefined,
      company_institute:
        showStudentFields || showWorkFields ? optionalTrim(companyInstitute) : undefined,
      role: showWorkFields ? optionalTrim(role) : undefined,
      service_type: optionalTrim(serviceType),
      source_project: optionalTrim(sourceProject),
      city: optionalTrim(city),
      state: optionalTrim(stateVal),
      country: optionalTrim(country),
      postal_code: optionalTrim(postalCode),
      address: optionalTrim(address),
      notes: optionalTrim(notes),
    }

    setIsSubmitting(true)
    try {
      const created = await createLead(organizationId, payload)
      onCreated(created)
      onClose()
    } catch (err) {
      setError(getErrorMessage(err, 'Failed to create lead.'))
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <form onSubmit={(e) => void handleSubmit(e)} aria-labelledby={titleId} className="flex flex-col">
      <div
        className="px-6 py-4 border-b flex items-center justify-between gap-3 sticky top-0 bg-white z-10"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <div>
          <h1
            id={titleId}
            className="text-[17px] font-semibold tracking-[-0.02em]"
            style={{ color: 'var(--te-ink-primary)' }}
          >
            Add New Lead
          </h1>
          <p className="text-[12px] mt-0.5" style={{ color: 'var(--te-ink-muted)' }}>
            Fields marked with <span className="text-[#DC2626]">*</span> are required.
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

      <div className="p-6 space-y-4">
        {error && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-[12.5px] text-[#B91C1C]"
          >
            {error}
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-6">
          <fieldset className="space-y-3">
            <legend
              className="text-[12px] font-semibold uppercase tracking-[0.05em] pb-1.5 border-b w-full"
              style={{ color: 'var(--te-ink-primary)', borderColor: 'var(--te-border-row)' }}
            >
              Lead Details*
            </legend>

            <div className="space-y-1">
              <label htmlFor="add-first-name" className="block text-[12px] font-medium">
                First Name <span className="text-[#DC2626]">*</span>
              </label>
              <input
                id="add-first-name"
                name="first_name"
                type="text"
                required
                autoFocus
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="add-last-name" className="block text-[12px] font-medium">
                Last Name
              </label>
              <input
                id="add-last-name"
                name="last_name"
                type="text"
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="add-phone-1" className="block text-[12px] font-medium">
                Phone 1 <span className="text-[#DC2626]">*</span>
              </label>
              <input
                id="add-phone-1"
                name="phone_1"
                type="tel"
                required
                value={phone1}
                onChange={(e) => setPhone1(e.target.value)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="add-phone-2" className="block text-[12px] font-medium">
                Phone 2
              </label>
              <input
                id="add-phone-2"
                name="phone_2"
                type="tel"
                value={phone2}
                onChange={(e) => setPhone2(e.target.value)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="add-email" className="block text-[12px] font-medium">
                Email id
              </label>
              <input
                id="add-email"
                name="email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="add-status" className="block text-[12px] font-medium">
                Initial Status
              </label>
              <select
                id="add-status"
                name="status"
                value={status}
                onChange={(e) => setStatus(e.target.value as LeadStatus)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              >
                {LEAD_STATUSES.map((item) => {
                  const restricted = item === 'Enrolled' && !isOrgAdmin
                  return (
                    <option key={item} value={item} disabled={restricted}>
                      {restricted ? `${item} (Admin only)` : item}
                    </option>
                  )
                })}
              </select>
            </div>

            <div className="space-y-1">
              <label htmlFor="add-next-follow-up" className="block text-[12px] font-medium">
                Next Follow Up
              </label>
              <input
                id="add-next-follow-up"
                name="next_follow_up"
                type="datetime-local"
                value={nextFollowUp}
                onChange={(e) => setNextFollowUp(e.target.value)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              />
            </div>

            {isOrgAdmin && status === 'Enrolled' && (
              <div
                className="sm:col-span-2 rounded-lg border p-3 space-y-2.5 bg-[#F8FAFC]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              >
                <div className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[#4B5563]">
                  Enrollment Payment Details
                </div>
                <PaymentFieldsSection
                  idPrefix="add-lead-payment"
                  paymentStatus={paymentStatus}
                  onPaymentStatusChange={(next) => {
                    setPaymentStatus(next)
                    if (error) setError(null)
                  }}
                  paidInput={paidAmountInput}
                  onPaidInputChange={(next) => {
                    setPaidAmountInput(next)
                    if (error) setError(null)
                  }}
                  remainingInput={remainingAmountInput}
                  onRemainingInputChange={(next) => {
                    setRemainingAmountInput(next)
                    if (error) setError(null)
                  }}
                  disabled={isSubmitting}
                />
              </div>
            )}

            {isOrgAdmin && (
              <div className="space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <label htmlFor="add-owner-id" className="block text-[12px] font-medium">
                    Assign Owner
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
                  id="add-owner-id"
                  name="owner_id"
                  value={ownerId}
                  onChange={(e) => setOwnerId(e.target.value)}
                  disabled={isSubmitting}
                  className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                  style={{ borderColor: 'var(--te-border-subtle)' }}
                >
                  {members.length === 0 ? (
                    <option value={currentUserId}>Self (current user)</option>
                  ) : (
                    members.map((member) => (
                      <option key={member.user_id} value={member.user_id}>
                        {member.name}
                        {member.user_id === currentUserId ? ' (You)' : ''}
                      </option>
                    ))
                  )}
                </select>
              </div>
            )}
          </fieldset>

          <fieldset className="space-y-3">
            <legend
              className="text-[12px] font-semibold uppercase tracking-[0.05em] pb-1.5 border-b w-full"
              style={{ color: 'var(--te-ink-primary)', borderColor: 'var(--te-border-row)' }}
            >
              Occupation &amp; Service Details
            </legend>

            <div className="space-y-1">
              <label htmlFor="add-occupation" className="block text-[12px] font-medium">
                Occupation
              </label>
              <select
                id="add-occupation"
                name="occupation"
                value={occupation}
                onChange={(e) => setOccupation(e.target.value as LeadOccupation | '')}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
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
                <div className="space-y-1">
                  <label htmlFor="add-course" className="block text-[12px] font-medium">
                    Course
                  </label>
                  <input
                    id="add-course"
                    name="course"
                    type="text"
                    value={course}
                    onChange={(e) => setCourse(e.target.value)}
                    disabled={isSubmitting}
                    className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                    style={{ borderColor: 'var(--te-border-subtle)' }}
                  />
                </div>

                <div className="space-y-1">
                  <label htmlFor="add-specialization" className="block text-[12px] font-medium">
                    Specializations
                  </label>
                  <input
                    id="add-specialization"
                    name="specialization"
                    type="text"
                    value={specialization}
                    onChange={(e) => setSpecialization(e.target.value)}
                    disabled={isSubmitting}
                    className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                    style={{ borderColor: 'var(--te-border-subtle)' }}
                  />
                </div>

                <div className="space-y-1">
                  <label htmlFor="add-company-institute" className="block text-[12px] font-medium">
                    Univ/Inst
                  </label>
                  <input
                    id="add-company-institute"
                    name="company_institute"
                    type="text"
                    value={companyInstitute}
                    onChange={(e) => setCompanyInstitute(e.target.value)}
                    disabled={isSubmitting}
                    className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                    style={{ borderColor: 'var(--te-border-subtle)' }}
                  />
                </div>
              </>
            )}

            {showWorkFields && (
              <>
                <div className="space-y-1">
                  <label htmlFor="add-company-institute" className="block text-[12px] font-medium">
                    {getCompanyFieldLabel(occupation)}
                  </label>
                  <input
                    id="add-company-institute"
                    name="company_institute"
                    type="text"
                    value={companyInstitute}
                    onChange={(e) => setCompanyInstitute(e.target.value)}
                    disabled={isSubmitting}
                    className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                    style={{ borderColor: 'var(--te-border-subtle)' }}
                  />
                </div>

                <div className="space-y-1">
                  <label htmlFor="add-role" className="block text-[12px] font-medium">
                    Role
                  </label>
                  <input
                    id="add-role"
                    name="role"
                    type="text"
                    value={role}
                    onChange={(e) => setRole(e.target.value)}
                    disabled={isSubmitting}
                    className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                    style={{ borderColor: 'var(--te-border-subtle)' }}
                  />
                </div>
              </>
            )}

            <div className="space-y-1">
              <label htmlFor="add-service-type" className="block text-[12px] font-medium">
                Service Type
              </label>
              <ServiceTypeInput
                id="add-service-type"
                value={serviceType}
                onChange={setServiceType}
                suggestions={serviceTypeSuggestions}
                disabled={isSubmitting}
                placeholder="Type or select service name"
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="add-source-project" className="block text-[12px] font-medium">
                Source
              </label>
              <input
                id="add-source-project"
                name="source_project"
                type="text"
                value={sourceProject}
                onChange={(e) => setSourceProject(e.target.value)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              />
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div className="space-y-1">
                <label htmlFor="add-city" className="block text-[12px] font-medium">
                  City
                </label>
                <input
                  id="add-city"
                  name="city"
                  type="text"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  disabled={isSubmitting}
                  className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                  style={{ borderColor: 'var(--te-border-subtle)' }}
                />
              </div>

              <div className="space-y-1">
                <label htmlFor="add-state" className="block text-[12px] font-medium">
                  State
                </label>
                <input
                  id="add-state"
                  name="state"
                  type="text"
                  value={stateVal}
                  onChange={(e) => setStateVal(e.target.value)}
                  disabled={isSubmitting}
                  className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                  style={{ borderColor: 'var(--te-border-subtle)' }}
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2.5">
              <div className="space-y-1">
                <label htmlFor="add-country" className="block text-[12px] font-medium">
                  Country
                </label>
                <input
                  id="add-country"
                  name="country"
                  type="text"
                  value={country}
                  onChange={(e) => setCountry(e.target.value)}
                  disabled={isSubmitting}
                  className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                  style={{ borderColor: 'var(--te-border-subtle)' }}
                />
              </div>

              <div className="space-y-1">
                <label htmlFor="add-postal-code" className="block text-[12px] font-medium">
                  Pin
                </label>
                <input
                  id="add-postal-code"
                  name="postal_code"
                  type="text"
                  value={postalCode}
                  onChange={(e) => setPostalCode(e.target.value)}
                  disabled={isSubmitting}
                  className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                  style={{ borderColor: 'var(--te-border-subtle)' }}
                />
              </div>
            </div>

            <div className="space-y-1">
              <label htmlFor="add-address" className="block text-[12px] font-medium">
                Address
              </label>
              <textarea
                id="add-address"
                name="address"
                rows={2}
                value={address}
                onChange={(e) => setAddress(e.target.value)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px] resize-y"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="add-notes" className="block text-[12px] font-medium">
                Static Note
              </label>
              <textarea
                id="add-notes"
                name="notes"
                rows={2}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px] resize-y"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              />
            </div>
          </fieldset>
        </div>
      </div>

      <div
        className="px-6 py-4 border-t flex items-center justify-end gap-2.5 sticky bottom-0 bg-white"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <button
          type="button"
          onClick={onClose}
          disabled={isSubmitting}
          className="te-btn rounded-lg border px-4 py-2 text-[13px] font-medium hover:bg-black/[0.03] cursor-pointer"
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
          className="te-btn te-btn-gradient rounded-lg px-4 py-2 text-[13px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-60 transition-all cursor-pointer"
        >
          {isSubmitting ? 'Creating Lead...' : 'Create Lead'}
        </button>
      </div>
    </form>
  )
}

export function AddLeadModal(props: AddLeadModalProps) {
  const titleId = useId()

  return (
    <ModalDialog
      open={props.open}
      onClose={props.onClose}
      titleId={titleId}
      allowLightDismiss={false}
      maxWidthClass="max-w-[600px]"
    >
      <AddLeadModalBody
        titleId={titleId}
        organizationId={props.organizationId}
        isOrgAdmin={props.isOrgAdmin}
        currentUserId={props.currentUserId}
        members={props.members}
        membersError={props.membersError}
        onRetryMembers={props.onRetryMembers}
        serviceTypeSuggestions={props.serviceTypeSuggestions}
        onClose={props.onClose}
        onCreated={props.onCreated}
      />
    </ModalDialog>
  )
}
