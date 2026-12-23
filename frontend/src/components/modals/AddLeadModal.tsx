import { type FormEvent, useId, useState } from 'react'
import { addCourseToCatalog, createLead } from '../../api/leads'
import type { SystemMemberItem } from '../../types/auth'
import {
  LEAD_OCCUPATIONS,
  LEAD_SERVICE_TYPES,
  LEAD_STATUSES,
  type Lead,
  type LeadCreate,
  type LeadOccupation,
  type LeadPaymentStatus,
  type LeadStatus,
} from '../../types/lead'
import { localInputToUtcIso } from '../../utils/datetime'
import {
  findMatchingCatalogCourse,
  getCompanyFieldLabel,
  isStudentOccupation,
  isWorkOccupation,
} from '../../utils/diff'
import { getErrorMessage } from '../../utils/errors'
import { validatePaymentInputs } from '../../utils/payment'
import { CloseIcon } from '../common/Icons'
import { LeadSourceInput } from '../common/LeadSourceInput'
import { ModalDialog } from '../common/ModalDialog'
import { SearchableCourseInput } from '../common/SearchableCourseInput'
import { PaymentFieldsSection } from './PaymentTrackingModal'

interface AddLeadModalProps {
  open: boolean
  isSystemAdmin: boolean
  currentUserId: string
  members: SystemMemberItem[]
  membersError?: string | null
  onRetryMembers?: () => void
  courseSuggestions?: string[]
  sourceSuggestions?: string[]
  onCourseAdded?: (createdName: string) => void
  onClose: () => void
  onCreated: (created: Lead) => void
}

function optionalTrim(value: string): string | undefined {
  const trimmed = value.trim()
  return trimmed ? trimmed : undefined
}

function AddLeadModalBody({
  titleId,
  isSystemAdmin,
  currentUserId,
  members,
  membersError,
  onRetryMembers,
  courseSuggestions = [],
  sourceSuggestions = [],
  onCourseAdded,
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
  const [degreeField, setDegreeField] = useState('')
  const [course, setCourse] = useState('')
  const [companyInstitute, setCompanyInstitute] = useState('')
  const [role, setRole] = useState('')
  const [serviceType, setServiceType] = useState('')
  const [serviceName, setServiceName] = useState('')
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

    if (status === 'Enrolled' && !isSystemAdmin) {
      setError('Only admins of the system can create a lead with Enrolled status.')
      return
    }

    let paymentFields: Pick<
      LeadCreate,
      'payment_status' | 'payment_paid_amount' | 'payment_remaining_amount'
    > = {}
    if (isSystemAdmin && status === 'Enrolled') {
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

    let resolvedCourse = serviceType === 'Training' ? optionalTrim(course) : undefined
    if (serviceType === 'Training' && resolvedCourse) {
      const matched = findMatchingCatalogCourse(resolvedCourse, courseSuggestions)
      if (matched) {
        resolvedCourse = matched
      } else if (!isSystemAdmin) {
        setError('Please select an existing course from the Course Name list. Only admins can add new courses.')
        return
      }
    }

    setIsSubmitting(true)
    try {
      if (serviceType === 'Training' && resolvedCourse && isSystemAdmin) {
        const matched = findMatchingCatalogCourse(resolvedCourse, courseSuggestions)
        if (!matched) {
          const added = await addCourseToCatalog(resolvedCourse.replace(/\s+/g, ' '))
          resolvedCourse = added.name
          onCourseAdded?.(added.name)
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
        owner_id: isSystemAdmin && ownerId ? ownerId : undefined,
        occupation: occupation || undefined,
        course: resolvedCourse,
        degree_field: showStudentFields ? optionalTrim(degreeField) : undefined,
        company_institute:
          showStudentFields || showWorkFields ? optionalTrim(companyInstitute) : undefined,
        role: showWorkFields ? optionalTrim(role) : undefined,
        service_type: optionalTrim(serviceType),
        service_name: serviceType === 'Corporate' ? optionalTrim(serviceName) : undefined,
        source_project: optionalTrim(sourceProject),
        city: optionalTrim(city),
        state: optionalTrim(stateVal),
        country: optionalTrim(country),
        postal_code: optionalTrim(postalCode),
        address: optionalTrim(address),
        notes: optionalTrim(notes),
      }

      const created = await createLead(payload)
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
                  const restricted = item === 'Enrolled' && !isSystemAdmin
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

            {isSystemAdmin && status === 'Enrolled' && (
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

            {isSystemAdmin && (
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
                  <label htmlFor="add-degree-field" className="block text-[12px] font-medium">
                    Degree and Field of Study
                  </label>
                  <input
                    id="add-degree-field"
                    name="degree_field"
                    type="text"
                    maxLength={200}
                    value={degreeField}
                    onChange={(e) => setDegreeField(e.target.value)}
                    disabled={isSubmitting}
                    placeholder="e.g., B.Tech in Computer Science"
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
              <select
                id="add-service-type"
                name="service_type"
                value={serviceType}
                onChange={(e) => setServiceType(e.target.value)}
                disabled={isSubmitting}
                className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              >
                <option value="">Select service type</option>
                {LEAD_SERVICE_TYPES.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </div>

            {serviceType === 'Training' && (
              <div className="space-y-1">
                <label htmlFor="add-training-course" className="block text-[12px] font-medium">
                  Course Name
                </label>
                <SearchableCourseInput
                  id="add-training-course"
                  name="course"
                  value={course}
                  onChange={setCourse}
                  courses={courseSuggestions}
                  canAddCourse={isSystemAdmin}
                  onCourseAdded={onCourseAdded}
                  disabled={isSubmitting}
                  placeholder="Search or select course name"
                />
              </div>
            )}

            {serviceType === 'Corporate' && (
              <div className="space-y-1">
                <label htmlFor="add-service-name" className="block text-[12px] font-medium">
                  Service Name
                </label>
                <input
                  id="add-service-name"
                  name="service_name"
                  type="text"
                  maxLength={120}
                  value={serviceName}
                  onChange={(e) => setServiceName(e.target.value)}
                  disabled={isSubmitting}
                  placeholder="Enter corporate service name"
                  className="te-input w-full rounded-lg border bg-[#FCFCFC] px-3 py-1.5 text-[13px]"
                  style={{ borderColor: 'var(--te-border-subtle)' }}
                />
              </div>
            )}

            <div className="space-y-1">
              <label htmlFor="add-source-project" className="block text-[12px] font-medium">
                Source
              </label>
              <LeadSourceInput
                id="add-source-project"
                name="source_project"
                value={sourceProject}
                onChange={setSourceProject}
                suggestions={sourceSuggestions}
                disabled={isSubmitting}
                placeholder="Select or enter lead source"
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
        isSystemAdmin={props.isSystemAdmin}
        currentUserId={props.currentUserId}
        members={props.members}
        membersError={props.membersError}
        onRetryMembers={props.onRetryMembers}
        courseSuggestions={props.courseSuggestions}
        sourceSuggestions={props.sourceSuggestions}
        onCourseAdded={props.onCourseAdded}
        onClose={props.onClose}
        onCreated={props.onCreated}
      />
    </ModalDialog>
  )
}
