import { type ChangeEvent, useEffect, useId, useMemo, useRef, useState } from 'react'
import {
  commitBulkLeads,
  downloadBulkLeadsTemplate,
  listBulkImportActiveUsers,
  previewBulkLeadsWorkbook,
} from '../../api/bulkImport'
import { listLeadCourses } from '../../api/leads'
import type {
  BulkActiveUserOption,
  BulkImportCommitResponse,
  BulkImportPreviewResponse,
  BulkLeadCommitItemRequest,
  BulkLeadShareGrantInput,
} from '../../types/bulkImport'
import { LEAD_SERVICE_TYPES, type LeadPermission } from '../../types/lead'
import { findMatchingCatalogCourse } from '../../utils/diff'
import { getErrorMessage } from '../../utils/errors'
import { CloseIcon, DownloadIcon, UploadIcon } from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'
import { SearchableCourseInput } from '../common/SearchableCourseInput'

interface BulkAddLeadsModalProps {
  open: boolean
  currentUserId: string
  onClose: () => void
  onImported: () => void
}

interface RowAssignment {
  ownerId: string
  shares: BulkLeadShareGrantInput[]
}

interface RowServiceOverride {
  service_type: string | null
  course: string | null
  service_name: string | null
}

function BulkAddLeadsBody({
  titleId,
  currentUserId,
  onClose,
  onImported,
}: Omit<BulkAddLeadsModalProps, 'open'> & { titleId: string }) {
  const fileInputRef = useRef<HTMLInputElement>(null)

  const [activeUsers, setActiveUsers] = useState<BulkActiveUserOption[]>([])
  const [usersError, setUsersError] = useState<string | null>(null)

  const [isDownloadingTemplate, setIsDownloadingTemplate] = useState(false)
  const [templateMessage, setTemplateMessage] = useState<string | null>(null)

  const [isPreviewing, setIsPreviewing] = useState(false)
  const [preview, setPreview] = useState<BulkImportPreviewResponse | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)

  const [selectedRowNumbers, setSelectedRowNumbers] = useState<Set<number>>(new Set())
  const [assignments, setAssignments] = useState<Record<number, RowAssignment>>({})
  const [serviceOverrides, setServiceOverrides] = useState<Record<number, RowServiceOverride>>({})

  const [courseCatalog, setCourseCatalog] = useState<string[]>([])
  const [bulkServiceType, setBulkServiceType] = useState<string>('')
  const [bulkCourse, setBulkCourse] = useState<string>('')
  const [bulkServiceName, setBulkServiceName] = useState<string>('')

  const [bulkSingleOwnerId, setBulkSingleOwnerId] = useState(currentUserId)
  const [distributeOwnerIds, setDistributeOwnerIds] = useState<string[]>([])
  const [bulkShareUserId, setBulkShareUserId] = useState('')
  const [bulkSharePermission, setBulkSharePermission] = useState<LeadPermission>('VIEW')
  const [bulkActionNotice, setBulkActionNotice] = useState<string | null>(null)

  const [rowShareDraft, setRowShareDraft] = useState<
    Record<number, { userId: string; permission: LeadPermission }>
  >({})

  const [isCommitting, setIsCommitting] = useState(false)
  const [commitError, setCommitError] = useState<string | null>(null)
  const [commitResult, setCommitResult] = useState<BulkImportCommitResponse | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    listBulkImportActiveUsers(controller.signal)
      .then((users) => {
        if (controller.signal.aborted) return
        setActiveUsers(users)
        setUsersError(null)
        if (users.length > 0) {
          const fallbackId = users.some((u) => u.user_id === currentUserId)
            ? currentUserId
            : users[0].user_id
          setBulkSingleOwnerId((prev) => prev || fallbackId)
          setDistributeOwnerIds((prev) =>
            prev.length > 0 ? prev : users.slice(0, 2).map((u) => u.user_id),
          )
          const firstNonDefault = users.find((u) => u.user_id !== fallbackId) ?? users[0]
          setBulkShareUserId((prev) => prev || firstNonDefault.user_id)
        }
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setUsersError(getErrorMessage(err, 'Unable to load active system users.'))
      })
    listLeadCourses(controller.signal)
      .then((courses) => {
        if (controller.signal.aborted) return
        setCourseCatalog(courses)
      })
      .catch(() => {
        // Non-fatal; SearchableCourseInput still lets admin add courses if needed.
      })
    return () => controller.abort()
  }, [currentUserId])

  const userById = useMemo(() => {
    const map: Record<string, BulkActiveUserOption> = {}
    for (const u of activeUsers) {
      map[u.user_id] = u
    }
    return map
  }, [activeUsers])

  const ownerDistributionSummary = useMemo(() => {
    if (!preview || !preview.can_import) return []
    const counts: Record<string, number> = {}
    for (const row of preview.rows) {
      const ownerId = assignments[row.row_number]?.ownerId || currentUserId
      counts[ownerId] = (counts[ownerId] ?? 0) + 1
    }
    return Object.entries(counts).map(([ownerId, count]) => ({
      ownerId,
      name: userById[ownerId]?.name ?? 'Assigned User',
      count,
    }))
  }, [assignments, currentUserId, preview, userById])

  async function handleDownloadTemplate() {
    if (isDownloadingTemplate) return
    setIsDownloadingTemplate(true)
    setTemplateMessage(null)
    setUploadError(null)
    try {
      const filename = await downloadBulkLeadsTemplate()
      setTemplateMessage(`Downloaded ${filename}`)
    } catch (err) {
      setUploadError(getErrorMessage(err, 'Failed to download Excel template.'))
    } finally {
      setIsDownloadingTemplate(false)
    }
  }

  async function handleFileSelected(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file || isPreviewing) return

    setUploadError(null)
    setCommitError(null)
    setCommitResult(null)
    setBulkActionNotice(null)
    setIsPreviewing(true)
    try {
      const res = await previewBulkLeadsWorkbook(file)
      setPreview(res)

      const nextAssignments: Record<number, RowAssignment> = {}
      const nextSelected = new Set<number>()
      const defaultOwner =
        activeUsers.find((u) => u.user_id === currentUserId)?.user_id ??
        activeUsers[0]?.user_id ??
        currentUserId

      for (const row of res.rows) {
        nextAssignments[row.row_number] = {
          ownerId: row.suggested_owner_id ?? defaultOwner,
          shares: [],
        }
        if (row.is_valid) {
          nextSelected.add(row.row_number)
        }
      }
      setAssignments(nextAssignments)
      setServiceOverrides({})
      setSelectedRowNumbers(nextSelected)
      setRowShareDraft({})
    } catch (err) {
      setPreview(null)
      setUploadError(getErrorMessage(err, 'Unable to validate the uploaded Excel file.'))
    } finally {
      setIsPreviewing(false)
    }
  }

  function updateRowOwner(rowNumber: number, nextOwnerId: string) {
    setCommitError(null)
    setAssignments((prev) => {
      const current = prev[rowNumber] ?? { ownerId: currentUserId, shares: [] }
      return {
        ...prev,
        [rowNumber]: {
          ownerId: nextOwnerId,
          shares: current.shares.filter((s) => s.user_id !== nextOwnerId),
        },
      }
    })
  }

  function addRowShare(rowNumber: number, userId: string, permission: LeadPermission) {
    if (!userId) return
    setCommitError(null)
    setAssignments((prev) => {
      const current = prev[rowNumber] ?? { ownerId: currentUserId, shares: [] }
      if (current.ownerId === userId) {
        setBulkActionNotice('Selected user is already the lead owner and does not need shared access.')
        return prev
      }
      const filtered = current.shares.filter((s) => s.user_id !== userId)
      return {
        ...prev,
        [rowNumber]: {
          ...current,
          shares: [...filtered, { user_id: userId, permission }],
        },
      }
    })
  }

  function removeRowShare(rowNumber: number, userId: string) {
    setCommitError(null)
    setAssignments((prev) => {
      const current = prev[rowNumber]
      if (!current) return prev
      return {
        ...prev,
        [rowNumber]: {
          ...current,
          shares: current.shares.filter((s) => s.user_id !== userId),
        },
      }
    })
  }

  function toggleSelectAll(checked: boolean) {
    if (!preview) return
    if (!checked) {
      setSelectedRowNumbers(new Set())
      return
    }
    setSelectedRowNumbers(new Set(preview.rows.map((r) => r.row_number)))
  }

  function toggleRowSelection(rowNumber: number) {
    setSelectedRowNumbers((prev) => {
      const next = new Set(prev)
      if (next.has(rowNumber)) {
        next.delete(rowNumber)
      } else {
        next.add(rowNumber)
      }
      return next
    })
  }

  function handleApplySingleOwnerToSelected() {
    if (!preview || selectedRowNumbers.size === 0 || !bulkSingleOwnerId) return
    setAssignments((prev) => {
      const next = { ...prev }
      for (const rowNum of selectedRowNumbers) {
        const current = next[rowNum] ?? { ownerId: bulkSingleOwnerId, shares: [] }
        next[rowNum] = {
          ownerId: bulkSingleOwnerId,
          shares: current.shares.filter((s) => s.user_id !== bulkSingleOwnerId),
        }
      }
      return next
    })
    const ownerName = userById[bulkSingleOwnerId]?.name ?? 'selected owner'
    setBulkActionNotice(`Assigned ${selectedRowNumbers.size} lead(s) to owner ${ownerName}.`)
  }

  function handleDistributeAcrossOwners() {
    if (!preview || selectedRowNumbers.size === 0 || distributeOwnerIds.length === 0) return
    const orderedSelected = preview.rows
      .map((r) => r.row_number)
      .filter((rn) => selectedRowNumbers.has(rn))

    setAssignments((prev) => {
      const next = { ...prev }
      orderedSelected.forEach((rowNum, index) => {
        const targetOwnerId = distributeOwnerIds[index % distributeOwnerIds.length]
        const current = next[rowNum] ?? { ownerId: targetOwnerId, shares: [] }
        next[rowNum] = {
          ownerId: targetOwnerId,
          shares: current.shares.filter((s) => s.user_id !== targetOwnerId),
        }
      })
      return next
    })
    setBulkActionNotice(
      `Distributed ${orderedSelected.length} lead(s) evenly across ${distributeOwnerIds.length} owner(s).`,
    )
  }

  function handleApplySharedAccessToSelected() {
    if (!preview || selectedRowNumbers.size === 0 || !bulkShareUserId) return
    let skippedOwnedCount = 0
    let appliedCount = 0

    setAssignments((prev) => {
      const next = { ...prev }
      for (const rowNum of selectedRowNumbers) {
        const current = next[rowNum] ?? { ownerId: currentUserId, shares: [] }
        if (current.ownerId === bulkShareUserId) {
          skippedOwnedCount += 1
          continue
        }
        appliedCount += 1
        next[rowNum] = {
          ...current,
          shares: [
            ...current.shares.filter((s) => s.user_id !== bulkShareUserId),
            { user_id: bulkShareUserId, permission: bulkSharePermission },
          ],
        }
      }
      return next
    })

    const shareName = userById[bulkShareUserId]?.name ?? 'user'
    setBulkActionNotice(
      skippedOwnedCount > 0
        ? `Granted ${bulkSharePermission} access to ${shareName} on ${appliedCount} lead(s) (skipped ${skippedOwnedCount} lead(s) owned by ${shareName}).`
        : `Granted ${bulkSharePermission} access to ${shareName} on ${appliedCount} lead(s).`,
    )
  }

  function handleClearSharedAccessOnSelected() {
    if (selectedRowNumbers.size === 0) return
    setAssignments((prev) => {
      const next = { ...prev }
      for (const rowNum of selectedRowNumbers) {
        const current = next[rowNum]
        if (current) {
          next[rowNum] = { ...current, shares: [] }
        }
      }
      return next
    })
    setBulkActionNotice(`Cleared shared access grants on ${selectedRowNumbers.size} selected lead(s).`)
  }

  const matchedBulkCourse = useMemo(
    () => findMatchingCatalogCourse(bulkCourse, courseCatalog),
    [bulkCourse, courseCatalog],
  )

  const canApplyBulkService =
    selectedRowNumbers.size > 0 &&
    ((bulkServiceType === 'Training' && Boolean(matchedBulkCourse)) ||
      (bulkServiceType === 'Corporate' && bulkServiceName.trim().length > 0))

  function handleApplyServiceToSelected() {
    if (!preview || selectedRowNumbers.size === 0) return

    let nextOverride: RowServiceOverride
    let summaryLabel: string

    if (bulkServiceType === 'Training') {
      if (!matchedBulkCourse) {
        setBulkActionNotice('Select an existing course or add it to the catalogue first.')
        return
      }
      nextOverride = {
        service_type: 'Training',
        course: matchedBulkCourse,
        service_name: null,
      }
      summaryLabel = `Training · ${matchedBulkCourse}`
    } else if (bulkServiceType === 'Corporate') {
      const trimmedService = bulkServiceName.trim()
      if (!trimmedService) {
        setBulkActionNotice('Enter a corporate service name before applying.')
        return
      }
      nextOverride = {
        service_type: 'Corporate',
        course: null,
        service_name: trimmedService,
      }
      summaryLabel = `Corporate · ${trimmedService}`
    } else {
      return
    }

    setServiceOverrides((prev) => {
      const next = { ...prev }
      for (const rowNum of selectedRowNumbers) {
        next[rowNum] = nextOverride
      }
      return next
    })
    setBulkActionNotice(
      `Assigned ${summaryLabel} to ${selectedRowNumbers.size} selected lead(s).`,
    )
  }

  function handleClearServiceOnSelected() {
    if (selectedRowNumbers.size === 0) return
    setServiceOverrides((prev) => {
      const next = { ...prev }
      for (const rowNum of selectedRowNumbers) {
        next[rowNum] = {
          service_type: null,
          course: null,
          service_name: null,
        }
      }
      return next
    })
    setBulkActionNotice(`Cleared service/course on ${selectedRowNumbers.size} selected lead(s).`)
  }

  async function handleCommitImport() {
    if (!preview || !preview.can_import || isCommitting) return
    setCommitError(null)

    const commitRows: BulkLeadCommitItemRequest[] = preview.rows.map((row) => {
      const assignment = assignments[row.row_number]
      const ownerId = assignment?.ownerId || currentUserId
      const serviceOverride = serviceOverrides[row.row_number]
      return {
        row_number: row.row_number,
        first_name: row.first_name ?? '',
        last_name: row.last_name,
        phone_1: row.phone_1 ?? '',
        phone_2: row.phone_2,
        email: row.email,
        occupation: row.occupation,
        degree_field: row.degree_field,
        company_institute: row.company_institute,
        role: row.role,
        service_type: serviceOverride ? serviceOverride.service_type : row.service_type,
        course: serviceOverride ? serviceOverride.course : row.course,
        service_name: serviceOverride ? serviceOverride.service_name : row.service_name,
        source_project: row.source_project,
        status: row.status,
        next_follow_up: row.next_follow_up,
        city: row.city,
        state: row.state,
        country: row.country,
        address: row.address,
        postal_code: row.postal_code,
        notes: row.notes,
        owner_id: ownerId,
        shared_access: (assignment?.shares ?? []).filter((s) => s.user_id !== ownerId),
      }
    })

    setIsCommitting(true)
    try {
      const result = await commitBulkLeads(commitRows)
      setCommitResult(result)
      onImported()
    } catch (err) {
      setCommitError(getErrorMessage(err, 'Bulk lead import failed. No leads were created.'))
    } finally {
      setIsCommitting(false)
    }
  }

  return (
    <div className="flex flex-col max-h-[90vh]" aria-labelledby={titleId}>
      <div
        className="px-5 py-4 border-b flex items-center justify-between gap-3 shrink-0"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <div>
          <h1
            id={titleId}
            className="text-[17px] font-semibold tracking-[-0.02em]"
            style={{ color: 'var(--te-ink-primary)' }}
          >
            Bulk Add Leads (Admin)
          </h1>
          <p className="text-[12px] mt-0.5" style={{ color: 'var(--te-ink-muted)' }}>
            Download the Excel template, validate all rows, and assign single owners plus Edit/View sharing before importing.
          </p>
        </div>

        <button
          type="button"
          onClick={onClose}
          disabled={isCommitting}
          aria-label="Close bulk add leads modal"
          className="te-btn rounded-lg p-1.5 text-[#667085] hover:bg-black/[0.04] hover:text-[#16181D] cursor-pointer"
        >
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto te-scroll-pane p-5 space-y-4">
        {usersError && (
          <div
            role="alert"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2 text-[12.5px] text-[#B91C1C]"
          >
            {usersError}
          </div>
        )}

        {commitResult ? (
          <div className="space-y-4">
            <div
              role="status"
              aria-live="polite"
              className="rounded-xl border border-[#BBF7D0] bg-[#ECFDF3] p-4 space-y-1"
            >
              <div className="text-[14px] font-semibold text-[#166534]">
                Successfully imported {commitResult.imported_count} lead(s)
              </div>
              <p className="text-[12.5px] text-[#15803D]">
                All leads, sequential Lead IDs, owner assignments, shared permissions, timeline entries, and notifications have been saved atomically.
              </p>
            </div>

            <div
              tabIndex={0}
              role="region"
              aria-label="Imported leads summary"
              className="overflow-auto max-h-72 rounded-xl border border-[#E5E7EB]"
            >
              <table className="w-full text-left text-[12.5px] border-collapse">
                <thead className="bg-[#F8FAFC] text-[#4B5563] sticky top-0 border-b border-[#E5E7EB]">
                  <tr>
                    <th scope="col" className="px-3.5 py-2 font-semibold">Lead ID</th>
                    <th scope="col" className="px-3.5 py-2 font-semibold">Lead Name</th>
                    <th scope="col" className="px-3.5 py-2 font-semibold">Owner</th>
                    <th scope="col" className="px-3.5 py-2 font-semibold">Shared Users</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EEF1F4] bg-white">
                  {commitResult.leads.map((item) => (
                    <tr key={item.id}>
                      <td className="px-3.5 py-2 font-mono font-semibold text-[#111827]">
                        {item.lead_code ?? item.id}
                      </td>
                      <td className="px-3.5 py-2 font-medium text-[#111827]">{item.full_name}</td>
                      <td className="px-3.5 py-2 text-[#4B5563]">{item.owner_name}</td>
                      <td className="px-3.5 py-2 text-[#4B5563] tabular-nums">{item.shared_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div
                className="rounded-xl border p-3.5 bg-[#F8FAFC] space-y-2.5"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12.5px] font-semibold text-[#111827]">
                    1. Download Excel Template
                  </span>
                  <span className="rounded border border-[#BFDBFE] bg-[#EFF6FF] px-1.5 py-0.5 text-[10.5px] font-semibold text-[#0A66FF]">
                    .xlsx
                  </span>
                </div>
                <p className="text-[12px] text-[#4B5563] leading-relaxed">
                  Includes current fields (<strong>First Name *</strong>, <strong>Phone 1 *</strong>,{' '}
                  <strong>Degree and Field of Study</strong>, <strong>Service Type</strong>,{' '}
                  <strong>Course Name</strong>, <strong>Lead Source</strong>) plus dropdown guidance with no real client data.
                </p>
                <div className="flex items-center gap-2.5">
                  <button
                    type="button"
                    onClick={() => void handleDownloadTemplate()}
                    disabled={isDownloadingTemplate}
                    className="te-btn inline-flex items-center gap-1.5 rounded-lg border border-[#E5E7EB] bg-white px-3 py-1.5 text-[12.5px] font-semibold text-[#111827] hover:bg-[#F3F4F6] disabled:opacity-50 transition-colors cursor-pointer"
                  >
                    <DownloadIcon className="h-3.5 w-3.5 text-[#0A66FF]" />
                    {isDownloadingTemplate ? 'Generating...' : 'Download .xlsx Template'}
                  </button>
                  {templateMessage && (
                    <span className="text-[11.5px] text-[#166534] font-medium">
                      {templateMessage}
                    </span>
                  )}
                </div>
              </div>

              <div
                className="rounded-xl border p-3.5 bg-[#F8FAFC] space-y-2.5"
                style={{ borderColor: 'var(--te-border-subtle)' }}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12.5px] font-semibold text-[#111827]">
                    2. Upload Completed Workbook
                  </span>
                  {preview && (
                    <span className="text-[11px] font-medium text-[#4B5563] truncate max-w-[180px]">
                      {preview.filename}
                    </span>
                  )}
                </div>
                <p className="text-[12px] text-[#4B5563] leading-relaxed">
                  All rows are validated before import. If any row has an error or duplicate, import is blocked until you fix the file and re-upload.
                </p>
                <div className="flex flex-wrap items-center gap-2.5">
                  <input
                    ref={fileInputRef}
                    id="bulk-leads-file-input"
                    type="file"
                    accept=".xlsx"
                    onChange={(e) => void handleFileSelected(e)}
                    disabled={isPreviewing || isCommitting}
                    className="sr-only"
                  />
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={isPreviewing || isCommitting}
                    className="te-btn te-btn-gradient inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-[12.5px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-60 cursor-pointer"
                  >
                    <UploadIcon className="h-3.5 w-3.5" />
                    {isPreviewing
                      ? 'Validating Workbook...'
                      : preview
                        ? 'Upload Corrected .xlsx'
                        : 'Upload .xlsx File'}
                  </button>
                  {preview && (
                    <span className="text-[11.5px] text-[#4B5563] tabular-nums">
                      {preview.total_rows} row(s):{' '}
                      <strong className="text-[#166534]">{preview.valid_count} valid</strong>
                      {preview.error_count > 0 && (
                        <>
                          {' · '}
                          <strong className="text-[#B91C1C]">{preview.error_count} error(s)</strong>
                        </>
                      )}
                    </span>
                  )}
                </div>
              </div>
            </div>

            {uploadError && (
              <div
                role="alert"
                className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-[12.5px] text-[#B91C1C]"
              >
                {uploadError}
              </div>
            )}

            {commitError && (
              <div
                role="alert"
                className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-[12.5px] text-[#B91C1C]"
              >
                {commitError}
              </div>
            )}

            {preview && (
              <>
                <div
                  role="status"
                  aria-live="polite"
                  className={`rounded-xl border px-3.5 py-2.5 text-[12.5px] ${
                    preview.error_count > 0
                      ? 'border-[#FECACA] bg-[#FEF2F2] text-[#991B1B]'
                      : 'border-[#BBF7D0] bg-[#ECFDF3] text-[#166534]'
                  }`}
                >
                  <strong>
                    {preview.error_count > 0
                      ? `Import blocked (${preview.error_count} invalid row${preview.error_count === 1 ? '' : 's'}): `
                      : 'Validation passed: '}
                  </strong>
                  {preview.policy_note}
                </div>

                {preview.can_import && (
                  <div className="rounded-xl border border-[#E5E7EB] bg-[#F8FAFC] p-3.5 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h2 className="text-[12.5px] font-semibold text-[#111827]">
                          Ownership &amp; Shared Access Controls
                        </h2>
                        <p className="text-[11.5px] text-[#4B5563]">
                          Each lead has <strong>one Owner</strong>. Additional users may receive shared <strong>Edit</strong> or <strong>View</strong> access.
                        </p>
                      </div>
                      <div className="flex items-center gap-2 text-[11.5px]">
                        <span className="font-semibold text-[#111827] tabular-nums">
                          Selected: {selectedRowNumbers.size} / {preview.rows.length}
                        </span>
                        <button
                          type="button"
                          onClick={() => toggleSelectAll(true)}
                          className="te-btn rounded border border-[#E5E7EB] bg-white px-2 py-0.5 text-[11px] font-medium text-[#111827] hover:bg-[#F3F4F6] cursor-pointer"
                        >
                          Select all
                        </button>
                        <button
                          type="button"
                          onClick={() => toggleSelectAll(false)}
                          className="te-btn rounded border border-[#E5E7EB] bg-white px-2 py-0.5 text-[11px] font-medium text-[#4B5563] hover:bg-[#F3F4F6] cursor-pointer"
                        >
                          Clear
                        </button>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
                      <div className="rounded-lg border border-[#E5E7EB] bg-white p-2.5 space-y-2">
                        <label
                          htmlFor="bulk-single-owner-select"
                          className="block text-[11.5px] font-semibold text-[#111827]"
                        >
                          Assign Selected to One Owner
                        </label>
                        <div className="flex items-center gap-1.5">
                          <select
                            id="bulk-single-owner-select"
                            value={bulkSingleOwnerId}
                            onChange={(e) => setBulkSingleOwnerId(e.target.value)}
                            className="te-input min-w-0 flex-1 rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-2 py-1 text-[12px] text-[#111827]"
                          >
                            {activeUsers.map((u) => (
                              <option key={u.user_id} value={u.user_id}>
                                {u.name} ({u.role})
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            disabled={selectedRowNumbers.size === 0 || !bulkSingleOwnerId}
                            onClick={handleApplySingleOwnerToSelected}
                            className="te-btn shrink-0 rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1 text-[11.5px] font-semibold text-[#111827] hover:bg-[#F8FAFC] disabled:opacity-45 cursor-pointer"
                          >
                            Apply
                          </button>
                        </div>
                      </div>

                      <div className="rounded-lg border border-[#E5E7EB] bg-white p-2.5 space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[11.5px] font-semibold text-[#111827]">
                            Distribute Across Multiple Owners
                          </span>
                          <button
                            type="button"
                            disabled={
                              selectedRowNumbers.size === 0 || distributeOwnerIds.length === 0
                            }
                            onClick={handleDistributeAcrossOwners}
                            className="te-btn shrink-0 rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] px-2 py-0.5 text-[11px] font-semibold text-[#0A66FF] hover:brightness-95 disabled:opacity-45 cursor-pointer"
                          >
                            Distribute Evenly
                          </button>
                        </div>
                        <div className="flex flex-wrap gap-1.5 max-h-16 overflow-y-auto">
                          {activeUsers.map((u) => {
                            const checked = distributeOwnerIds.includes(u.user_id)
                            return (
                              <label
                                key={u.user_id}
                                className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[11px] cursor-pointer ${
                                  checked
                                    ? 'border-[#BFDBFE] bg-[#EFF6FF] text-[#0A66FF] font-medium'
                                    : 'border-[#E5E7EB] bg-[#F8FAFC] text-[#4B5563]'
                                }`}
                              >
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={() =>
                                    setDistributeOwnerIds((prev) =>
                                      prev.includes(u.user_id)
                                        ? prev.filter((id) => id !== u.user_id)
                                        : [...prev, u.user_id],
                                    )
                                  }
                                />
                                <span>{u.name}</span>
                              </label>
                            )
                          })}
                        </div>
                      </div>

                      <div className="rounded-lg border border-[#E5E7EB] bg-white p-2.5 space-y-2">
                        <span className="block text-[11.5px] font-semibold text-[#111827]">
                          Grant Shared Access to Selected
                        </span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <select
                            aria-label="User to grant shared access"
                            value={bulkShareUserId}
                            onChange={(e) => setBulkShareUserId(e.target.value)}
                            className="te-input min-w-0 flex-1 rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-2 py-1 text-[12px] text-[#111827]"
                          >
                            {activeUsers.map((u) => (
                              <option key={u.user_id} value={u.user_id}>
                                {u.name}
                              </option>
                            ))}
                          </select>
                          <select
                            aria-label="Shared permission level"
                            value={bulkSharePermission}
                            onChange={(e) =>
                              setBulkSharePermission(e.target.value as LeadPermission)
                            }
                            className="te-input w-20 rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-2 py-1 text-[12px] text-[#111827]"
                          >
                            <option value="VIEW">View</option>
                            <option value="EDIT">Edit</option>
                          </select>
                          <button
                            type="button"
                            disabled={selectedRowNumbers.size === 0 || !bulkShareUserId}
                            onClick={handleApplySharedAccessToSelected}
                            className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-2 py-1 text-[11px] font-semibold text-[#111827] hover:bg-[#F8FAFC] disabled:opacity-45 cursor-pointer"
                          >
                            Add
                          </button>
                          <button
                            type="button"
                            disabled={selectedRowNumbers.size === 0}
                            onClick={handleClearSharedAccessOnSelected}
                            className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-2 py-1 text-[11px] text-[#4B5563] hover:bg-[#F8FAFC] disabled:opacity-45 cursor-pointer"
                          >
                            Clear
                          </button>
                        </div>
                      </div>
                    </div>

                    <div className="rounded-lg border border-[#E5E7EB] bg-white p-2.5 space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[11.5px] font-semibold text-[#111827]">
                          Assign Service or Course to Selected Leads
                        </span>
                        <span className="text-[11px] text-[#6B7280]">
                          Applies to all checked rows ({selectedRowNumbers.size})
                        </span>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-[180px_1fr_auto] gap-2 items-center">
                        <select
                          aria-label="Bulk service type"
                          value={bulkServiceType}
                          onChange={(e) => {
                            const nextType = e.target.value
                            setBulkServiceType(nextType)
                            if (nextType === 'Training') {
                              setBulkServiceName('')
                            } else if (nextType === 'Corporate') {
                              setBulkCourse('')
                            } else {
                              setBulkCourse('')
                              setBulkServiceName('')
                            }
                          }}
                          className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-2.5 py-1.5 text-[12px] text-[#111827]"
                        >
                          <option value="">Select service type</option>
                          {LEAD_SERVICE_TYPES.map((item) => (
                            <option key={item} value={item}>
                              {item}
                            </option>
                          ))}
                        </select>

                        {bulkServiceType === 'Training' ? (
                          <SearchableCourseInput
                            id="bulk-import-course"
                            name="bulk_course"
                            value={bulkCourse}
                            onChange={setBulkCourse}
                            courses={courseCatalog}
                            canAddCourse
                            onCourseAdded={(created) =>
                              setCourseCatalog((prev) =>
                                prev.includes(created) ? prev : [...prev, created].sort(),
                              )
                            }
                            placeholder="Search or select course name"
                            inputClassName="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-2.5 py-1.5 text-[12px] text-[#111827]"
                          />
                        ) : bulkServiceType === 'Corporate' ? (
                          <input
                            type="text"
                            aria-label="Bulk corporate service name"
                            value={bulkServiceName}
                            onChange={(e) => setBulkServiceName(e.target.value)}
                            maxLength={120}
                            placeholder="Enter corporate service name"
                            className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-2.5 py-1.5 text-[12px] text-[#111827]"
                          />
                        ) : (
                          <div className="text-[11.5px] text-[#6B7280] px-1">
                            Choose Training (course) or Corporate (service) to assign across selected leads.
                          </div>
                        )}

                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={!canApplyBulkService}
                            onClick={handleApplyServiceToSelected}
                            className="te-btn rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] px-3 py-1.5 text-[11.5px] font-semibold text-[#0A66FF] hover:brightness-95 disabled:opacity-45 cursor-pointer"
                          >
                            Apply to Selected
                          </button>
                          <button
                            type="button"
                            disabled={selectedRowNumbers.size === 0}
                            onClick={handleClearServiceOnSelected}
                            className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1.5 text-[11.5px] text-[#4B5563] hover:bg-[#F8FAFC] disabled:opacity-45 cursor-pointer"
                          >
                            Clear
                          </button>
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px]">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-medium text-[#4B5563]">Owner split:</span>
                        {ownerDistributionSummary.map((entry) => (
                          <span
                            key={entry.ownerId}
                            className="rounded-full border border-[#E5E7EB] bg-white px-2 py-0.5 text-[11px] font-medium text-[#111827] tabular-nums"
                          >
                            {entry.name}: {entry.count}
                          </span>
                        ))}
                      </div>
                      {bulkActionNotice && (
                        <span className="text-[#0A66FF] font-medium">{bulkActionNotice}</span>
                      )}
                    </div>
                  </div>
                )}

                <div
                  tabIndex={0}
                  role="region"
                  aria-label="Bulk import review table"
                  className="overflow-auto max-h-[340px] rounded-xl border border-[#E5E7EB]"
                >
                  <table className="w-full text-left text-[12px] border-collapse">
                    <thead className="bg-[#F8FAFC] text-[#4B5563] sticky top-0 z-10 border-b border-[#E5E7EB]">
                      <tr>
                        <th scope="col" className="px-2.5 py-2 w-8">
                          <input
                            type="checkbox"
                            aria-label="Select all leads"
                            checked={
                              preview.rows.length > 0 &&
                              selectedRowNumbers.size === preview.rows.length
                            }
                            onChange={(e) => toggleSelectAll(e.target.checked)}
                          />
                        </th>
                        <th scope="col" className="px-2.5 py-2 font-semibold w-12">Row</th>
                        <th scope="col" className="px-2.5 py-2 font-semibold min-w-[210px]">
                          Lead Details
                        </th>
                        <th scope="col" className="px-2.5 py-2 font-semibold min-w-[180px]">
                          Validation
                        </th>
                        <th scope="col" className="px-2.5 py-2 font-semibold min-w-[170px]">
                          Lead Owner (1)
                        </th>
                        <th scope="col" className="px-2.5 py-2 font-semibold min-w-[220px]">
                          Shared Access (Edit / View)
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#EEF1F4] bg-white">
                      {preview.rows.map((row) => {
                        const rowAssign = assignments[row.row_number] ?? {
                          ownerId: currentUserId,
                          shares: [],
                        }
                        const shareCandidates = activeUsers.filter(
                          (u) => u.user_id !== rowAssign.ownerId,
                        )
                        const draftForRow = rowShareDraft[row.row_number] ?? {
                          userId: shareCandidates[0]?.user_id ?? '',
                          permission: 'VIEW' as LeadPermission,
                        }
                        const fullName = [row.first_name, row.last_name]
                          .filter(Boolean)
                          .join(' ') || '—'
                        const serviceOverride = serviceOverrides[row.row_number]
                        const displayServiceType = serviceOverride
                          ? serviceOverride.service_type
                          : row.service_type
                        const displayCourse = serviceOverride
                          ? serviceOverride.course
                          : row.course
                        const displayServiceName = serviceOverride
                          ? serviceOverride.service_name
                          : row.service_name

                        return (
                          <tr
                            key={row.row_number}
                            className={row.is_valid ? '' : 'bg-[#FEF2F2]/55'}
                          >
                            <td className="px-2.5 py-2.5 align-top">
                              <input
                                type="checkbox"
                                aria-label={`Select row ${row.row_number}`}
                                checked={selectedRowNumbers.has(row.row_number)}
                                onChange={() => toggleRowSelection(row.row_number)}
                              />
                            </td>
                            <td className="px-2.5 py-2.5 align-top font-mono text-[#6B7280] tabular-nums">
                              #{row.row_number}
                            </td>
                            <td className="px-2.5 py-2.5 align-top space-y-0.5">
                              <div className="font-semibold text-[#111827]">{fullName}</div>
                              <div className="text-[#4B5563]">
                                {row.phone_1 || 'Missing phone'}
                                {row.email ? ` · ${row.email}` : ''}
                              </div>
                              <div className="text-[11px] text-[#6B7280]">
                                {[
                                  displayServiceType,
                                  displayCourse || displayServiceName,
                                  row.source_project,
                                ]
                                  .filter(Boolean)
                                  .join(' · ') || 'No service or source'}
                              </div>
                            </td>
                            <td className="px-2.5 py-2.5 align-top">
                              {row.is_valid ? (
                                <span className="inline-flex rounded-full border border-[#BBF7D0] bg-[#ECFDF3] px-2 py-0.5 text-[11px] font-semibold text-[#166534]">
                                  Valid
                                </span>
                              ) : (
                                <div className="space-y-1">
                                  <span className="inline-flex rounded-full border border-[#FECACA] bg-[#FEF2F2] px-2 py-0.5 text-[11px] font-semibold text-[#B91C1C]">
                                    Invalid
                                  </span>
                                  <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-[#B91C1C]">
                                    {row.errors.map((errMsg, idx) => (
                                      <li key={idx}>{errMsg}</li>
                                    ))}
                                  </ul>
                                </div>
                              )}
                            </td>
                            <td className="px-2.5 py-2.5 align-top">
                              <select
                                aria-label={`Lead owner for row ${row.row_number}`}
                                value={rowAssign.ownerId}
                                disabled={!preview.can_import || isCommitting}
                                onChange={(e) =>
                                  updateRowOwner(row.row_number, e.target.value)
                                }
                                className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] px-2 py-1 text-[12px] text-[#111827] disabled:opacity-50"
                              >
                                {activeUsers.map((u) => (
                                  <option key={u.user_id} value={u.user_id}>
                                    {u.name}
                                  </option>
                                ))}
                              </select>
                            </td>
                            <td className="px-2.5 py-2.5 align-top space-y-1.5">
                              {rowAssign.shares.length > 0 && (
                                <div className="flex flex-wrap gap-1">
                                  {rowAssign.shares.map((grant) => (
                                    <span
                                      key={grant.user_id}
                                      className="inline-flex items-center gap-1 rounded-md border border-[#E5E7EB] bg-[#F8FAFC] px-1.5 py-0.5 text-[11px] text-[#111827]"
                                    >
                                      <span>
                                        {userById[grant.user_id]?.name ?? 'User'} ({grant.permission})
                                      </span>
                                      {preview.can_import && !isCommitting && (
                                        <button
                                          type="button"
                                          aria-label={`Remove shared access for ${userById[grant.user_id]?.name ?? 'user'} on row ${row.row_number}`}
                                          onClick={() =>
                                            removeRowShare(row.row_number, grant.user_id)
                                          }
                                          className="text-[#6B7280] hover:text-[#B91C1C] cursor-pointer"
                                        >
                                          ×
                                        </button>
                                      )}
                                    </span>
                                  ))}
                                </div>
                              )}
                              {preview.can_import && shareCandidates.length > 0 && (
                                <div className="flex items-center gap-1">
                                  <select
                                    aria-label={`Select user to share row ${row.row_number}`}
                                    value={draftForRow.userId}
                                    disabled={isCommitting}
                                    onChange={(e) =>
                                      setRowShareDraft((prev) => ({
                                        ...prev,
                                        [row.row_number]: {
                                          ...draftForRow,
                                          userId: e.target.value,
                                        },
                                      }))
                                    }
                                    className="te-input min-w-0 flex-1 rounded border border-[#E5E7EB] bg-white px-1.5 py-0.5 text-[11px] text-[#111827]"
                                  >
                                    {shareCandidates.map((u) => (
                                      <option key={u.user_id} value={u.user_id}>
                                        {u.name}
                                      </option>
                                    ))}
                                  </select>
                                  <select
                                    aria-label={`Permission for row ${row.row_number}`}
                                    value={draftForRow.permission}
                                    disabled={isCommitting}
                                    onChange={(e) =>
                                      setRowShareDraft((prev) => ({
                                        ...prev,
                                        [row.row_number]: {
                                          ...draftForRow,
                                          permission: e.target.value as LeadPermission,
                                        },
                                      }))
                                    }
                                    className="te-input w-16 rounded border border-[#E5E7EB] bg-white px-1 py-0.5 text-[11px] text-[#111827]"
                                  >
                                    <option value="VIEW">View</option>
                                    <option value="EDIT">Edit</option>
                                  </select>
                                  <button
                                    type="button"
                                    disabled={isCommitting || !draftForRow.userId}
                                    onClick={() =>
                                      addRowShare(
                                        row.row_number,
                                        draftForRow.userId,
                                        draftForRow.permission,
                                      )
                                    }
                                    className="te-btn rounded border border-[#E5E7EB] bg-white px-1.5 py-0.5 text-[11px] font-medium text-[#111827] hover:bg-[#F8FAFC] cursor-pointer"
                                  >
                                    +Share
                                  </button>
                                </div>
                              )}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </>
        )}
      </div>

      <div
        className="px-5 py-3.5 border-t flex items-center justify-between gap-3 bg-white shrink-0"
        style={{ borderColor: 'var(--te-border-subtle)' }}
      >
        <span className="text-[11.5px] text-[#6B7280]">
          {commitResult
            ? 'Import completed.'
            : preview
              ? preview.can_import
                ? `Ready to import ${preview.valid_count} lead(s).`
                : 'Fix Excel errors and re-upload to enable import.'
              : 'Upload an .xlsx workbook to validate leads.'}
        </span>

        <div className="flex items-center gap-2">
          {commitResult ? (
            <>
              <button
                type="button"
                onClick={() => {
                  setCommitResult(null)
                  setPreview(null)
                  setUploadError(null)
                  setCommitError(null)
                }}
                className="te-btn rounded-lg border px-3.5 py-1.5 text-[12.5px] font-medium hover:bg-black/[0.03] cursor-pointer"
                style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
              >
                Import Another File
              </button>
              <button
                type="button"
                onClick={onClose}
                className="te-btn te-btn-gradient rounded-lg px-4 py-1.5 text-[12.5px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 cursor-pointer"
              >
                Done
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={onClose}
                disabled={isCommitting}
                className="te-btn rounded-lg border px-3.5 py-1.5 text-[12.5px] font-medium hover:bg-black/[0.03] cursor-pointer"
                style={{ borderColor: 'var(--te-border-subtle)', color: 'var(--te-ink-ui)' }}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={!preview || !preview.can_import || isCommitting || activeUsers.length === 0}
                onClick={() => void handleCommitImport()}
                className="te-btn te-btn-gradient rounded-lg px-4 py-1.5 text-[12.5px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
              >
                {isCommitting
                  ? 'Importing Leads...'
                  : preview && preview.can_import
                    ? `Import ${preview.valid_count} Lead${preview.valid_count === 1 ? '' : 's'}`
                    : 'Import Leads'}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

export function BulkAddLeadsModal(props: BulkAddLeadsModalProps) {
  const titleId = useId()

  if (!props.open) return null

  return (
    <ModalDialog
      open={props.open}
      onClose={props.onClose}
      titleId={titleId}
      allowLightDismiss={false}
      maxWidthClass="max-w-[1100px]"
    >
      <BulkAddLeadsBody
        titleId={titleId}
        currentUserId={props.currentUserId}
        onClose={props.onClose}
        onImported={props.onImported}
      />
    </ModalDialog>
  )
}
