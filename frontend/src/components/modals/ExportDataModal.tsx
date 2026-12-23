import { useEffect, useId, useMemo, useState } from 'react'
import { exportLeadData, getLeadExportMetadata } from '../../api/export'
import type {
  ExportCategoryDescriptor,
  ExportFormat,
  ExportMetadataResponse,
  ExportMode,
} from '../../types/export'
import { LEAD_STATUSES, type LeadStatus } from '../../types/lead'
import { getErrorMessage } from '../../utils/errors'
import { CloseIcon, DownloadIcon } from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'

interface ExportDataModalProps {
  open: boolean
  onClose: () => void
}

const FORMAT_DETAILS: ReadonlyArray<{
  id: ExportFormat
  label: string
  ext: string
  description: string
}> = [
  {
    id: 'xlsx',
    label: 'Excel Workbook',
    ext: '.xlsx',
    description: 'Formatted tables, column widths, Summary sheet, and dedicated tabs for related logs.',
  },
  {
    id: 'csv',
    label: 'CSV Spreadsheet',
    ext: '.csv',
    description: 'UTF-8 spreadsheet file with formula-safe escaping and summarized related columns.',
  },
  {
    id: 'json',
    label: 'Structured JSON',
    ext: '.json',
    description: 'Full metadata envelope, applied filters, and nested arrays for related records.',
  },
  {
    id: 'pdf',
    label: 'PDF Statement',
    ext: '.pdf',
    description: 'Selectable-text landscape statement with report header, page numbers, and wrapped text.',
  },
]

const CORE_CUSTOM_DEFAULTS = new Set<string>([
  'lead_code',
  'full_name',
  'phone_1',
  'email',
  'service_type',
  'service_course',
  'source_project',
  'status',
  'owner_name',
  'next_follow_up',
  'created_at',
])

function ExportDataBody({
  titleId,
  onClose,
}: {
  titleId: string
  onClose: () => void
}) {
  const statusSelectId = useId()
  const ownerSelectId = useId()
  const archivedCheckboxId = useId()

  const [statusFilter, setStatusFilter] = useState<LeadStatus | ''>('')
  const [ownerIdFilter, setOwnerIdFilter] = useState('')
  const [includeArchived, setIncludeArchived] = useState(false)

  const [mode, setMode] = useState<ExportMode>('all')
  const [format, setFormat] = useState<ExportFormat>('xlsx')
  const [selectedFields, setSelectedFields] = useState<Set<string>>(
    () => new Set(CORE_CUSTOM_DEFAULTS),
  )

  const [metaState, setMetaState] = useState<{
    queryKey: string
    data: ExportMetadataResponse | null
    error: string | null
  }>({
    queryKey: '',
    data: null,
    error: null,
  })
  const [metaNonce, setMetaNonce] = useState(0)

  const [isExporting, setIsExporting] = useState(false)
  const [exportError, setExportError] = useState<string | null>(null)
  const [exportSuccess, setExportSuccess] = useState<string | null>(null)

  const currentMetaKey = `${statusFilter}|${ownerIdFilter}|${includeArchived ? '1' : '0'}|${metaNonce}`
  const isLoadingMeta = metaState.queryKey !== currentMetaKey
  const meta = metaState.data
  const metaError = metaState.queryKey === currentMetaKey ? metaState.error : null

  useEffect(() => {
    const controller = new AbortController()
    const keyForFetch = currentMetaKey

    getLeadExportMetadata(
      {
        status: statusFilter || null,
        owner_id: ownerIdFilter || null,
        include_archived: includeArchived,
      },
      controller.signal,
    )
      .then((response) => {
        if (controller.signal.aborted) return
        setMetaState({ queryKey: keyForFetch, data: response, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setMetaState((prev) => ({
          queryKey: keyForFetch,
          data: prev.data,
          error: getErrorMessage(err, 'Unable to load export metadata and lead counts.'),
        }))
      })

    return () => controller.abort()
  }, [currentMetaKey, statusFilter, ownerIdFilter, includeArchived])

  const categories: ExportCategoryDescriptor[] = useMemo(
    () => meta?.categories ?? [],
    [meta],
  )

  const allFieldKeys = useMemo(
    () => categories.flatMap((cat) => cat.fields.map((f) => f.key)),
    [categories],
  )

  const scalarFieldKeys = useMemo(
    () => categories.flatMap((cat) => cat.fields.filter((f) => !f.is_related).map((f) => f.key)),
    [categories],
  )

  const includedRelatedFields = useMemo(() => {
    const related = categories.flatMap((cat) => cat.fields.filter((f) => f.is_related))
    if (mode === 'all') {
      return related
    }
    return related.filter((f) => selectedFields.has(f.key))
  }, [categories, mode, selectedFields])

  const activeFiltersList = useMemo(() => {
    if (meta?.active_filters?.length) {
      return meta.active_filters
    }
    const ownerLabel =
      meta?.owners.find((o) => o.user_id === ownerIdFilter)?.name ?? 'Selected Owner'
    return [
      statusFilter ? `Status: ${statusFilter}` : 'Status: All Statuses',
      ownerIdFilter ? `Owner: ${ownerLabel}` : 'Owner: All Owners',
      includeArchived ? 'Archive Scope: Active + Archived' : 'Archive Scope: Active Leads Only',
    ]
  }, [meta, statusFilter, ownerIdFilter, includeArchived])

  const matchingCount = meta?.matching_count ?? 0
  const hasActiveFilter = Boolean(statusFilter || ownerIdFilter || includeArchived)
  const customFieldCount = selectedFields.size
  const canDownload =
    !isLoadingMeta &&
    !metaError &&
    !isExporting &&
    matchingCount > 0 &&
    (mode === 'all' || customFieldCount > 0)

  function toggleField(fieldKey: string) {
    setExportError(null)
    setExportSuccess(null)
    setSelectedFields((prev) => {
      const next = new Set(prev)
      if (next.has(fieldKey)) {
        next.delete(fieldKey)
      } else {
        next.add(fieldKey)
      }
      return next
    })
  }

  function toggleCategory(category: ExportCategoryDescriptor) {
    const keys = category.fields.map((f) => f.key)
    const allChecked = keys.every((k) => selectedFields.has(k))
    setExportError(null)
    setExportSuccess(null)
    setSelectedFields((prev) => {
      const next = new Set(prev)
      if (allChecked) {
        for (const k of keys) next.delete(k)
      } else {
        for (const k of keys) next.add(k)
      }
      return next
    })
  }

  async function handleExportDownload() {
    if (mode === 'custom' && selectedFields.size === 0) {
      setExportError('Select at least one field or category to export.')
      return
    }
    if (matchingCount === 0) {
      setExportError('No leads match the current filters. Adjust filters before exporting.')
      return
    }

    setIsExporting(true)
    setExportError(null)
    setExportSuccess(null)

    try {
      const orderedSelection =
        mode === 'custom'
          ? allFieldKeys.filter((k) => selectedFields.has(k))
          : []
      const filename = await exportLeadData({
        format,
        mode,
        fields: orderedSelection,
        status: statusFilter || null,
        owner_id: ownerIdFilter || null,
        include_archived: includeArchived,
      })
      setExportSuccess(
        `Downloaded ${filename} (${matchingCount} ${matchingCount === 1 ? 'lead' : 'leads'}).`,
      )
    } catch (err) {
      setExportError(getErrorMessage(err, 'Export failed. Please try again.'))
    } finally {
      setIsExporting(false)
    }
  }

  return (
    <div className="flex flex-col max-h-[90dvh]">
      <div className="flex items-start justify-between gap-3 px-6 py-4 border-b border-[#E5E7EB]">
        <div>
          <div className="flex items-center gap-2">
            <h2 id={titleId} className="text-[17px] font-semibold text-[#111827] tracking-[-0.02em]">
              Export Lead Data
            </h2>
            <span className="te-pill-badge rounded-[4px] border border-[#BFDBFE] bg-[#EFF6FF] px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide text-[#0A66FF]">
              Admin Only
            </span>
          </div>
          <p className="mt-0.5 text-[12.5px] text-[#6B7280]">
            Filter leads, choose all data or specific categories, and export as Excel, CSV, JSON, or a selectable-text PDF statement.
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close export window"
          className="te-btn h-8 w-8 rounded-[6px] inline-flex items-center justify-center text-[#6B7280] hover:bg-[#F3F4F6] hover:text-[#111827] cursor-pointer"
        >
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-5">
        {exportError && (
          <div
            role="alert"
            className="rounded-[6px] border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-[12.5px] text-[#B91C1C]"
          >
            {exportError}
          </div>
        )}

        {exportSuccess && (
          <div
            role="status"
            className="rounded-[6px] border border-[#BBF7D0] bg-[#F0FDF4] px-3.5 py-2.5 text-[12.5px] font-medium text-[#166534]"
          >
            {exportSuccess}
          </div>
        )}

        {/* Section 1: Filters & Live Pre-Download Summary */}
        <fieldset className="rounded-[8px] border border-[#E5E7EB] bg-[#F9FAFB] p-4 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <legend className="text-[12px] font-semibold uppercase tracking-wider text-[#374151]">
              1. Filter Leads
            </legend>
            {hasActiveFilter && (
              <button
                type="button"
                onClick={() => {
                  setStatusFilter('')
                  setOwnerIdFilter('')
                  setIncludeArchived(false)
                  setExportError(null)
                  setExportSuccess(null)
                }}
                className="te-btn text-[12px] font-medium text-[#0A66FF] hover:underline cursor-pointer"
              >
                Reset filters
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label
                htmlFor={statusSelectId}
                className="block text-[12px] font-medium text-[#374151] mb-1"
              >
                Lead Status
              </label>
              <select
                id={statusSelectId}
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value as LeadStatus | '')
                  setExportSuccess(null)
                }}
                className="w-full h-9 rounded-[6px] border border-[#D1D5DB] bg-white px-2.5 text-[13px] text-[#111827] focus:border-[#0A66FF] focus:outline-none"
              >
                <option value="">All Statuses</option>
                {LEAD_STATUSES.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor={ownerSelectId}
                className="block text-[12px] font-medium text-[#374151] mb-1"
              >
                Lead Owner
              </label>
              <select
                id={ownerSelectId}
                value={ownerIdFilter}
                onChange={(e) => {
                  setOwnerIdFilter(e.target.value)
                  setExportSuccess(null)
                }}
                className="w-full h-9 rounded-[6px] border border-[#D1D5DB] bg-white px-2.5 text-[13px] text-[#111827] focus:border-[#0A66FF] focus:outline-none"
              >
                <option value="">All Owners</option>
                {(meta?.owners ?? []).map((owner) => (
                  <option key={owner.user_id} value={owner.user_id}>
                    {owner.name}
                    {owner.is_active ? '' : ' (Inactive)'}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <label
            htmlFor={archivedCheckboxId}
            className="inline-flex items-center gap-2 text-[12.5px] text-[#374151] cursor-pointer select-none"
          >
            <input
              id={archivedCheckboxId}
              type="checkbox"
              checked={includeArchived}
              onChange={(e) => {
                setIncludeArchived(e.target.checked)
                setExportSuccess(null)
              }}
              className="h-4 w-4 rounded border-[#D1D5DB] text-[#0A66FF] focus:ring-[#0A66FF]"
            />
            <span>Include archived leads</span>
          </label>

          {/* Active filters + Matching count banner */}
          <div className="rounded-[6px] border border-[#E5E7EB] bg-white px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11.5px] font-semibold text-[#4B5563] mr-1">
                Active filters:
              </span>
              {activeFiltersList.map((label) => (
                <span
                  key={label}
                  className="inline-flex items-center rounded-[4px] border border-[#E5E7EB] bg-[#F3F4F6] px-2 py-0.5 text-[11.5px] font-medium text-[#1F2937]"
                >
                  {label}
                </span>
              ))}
            </div>

            <div className="flex items-center gap-2">
              {metaError ? (
                <div className="flex items-center gap-2">
                  <span className="text-[12px] text-[#DC2626]">{metaError}</span>
                  <button
                    type="button"
                    onClick={() => setMetaNonce((n) => n + 1)}
                    className="te-btn text-[12px] font-medium text-[#0A66FF] hover:underline cursor-pointer"
                  >
                    Retry
                  </button>
                </div>
              ) : (
                <span
                  data-testid="export-matching-count"
                  className={`inline-flex items-center rounded-[6px] px-2.5 py-1 text-[12.5px] font-semibold ${
                    matchingCount > 0
                      ? 'bg-[#EFF6FF] text-[#1D4ED8] border border-[#BFDBFE]'
                      : 'bg-[#FEF2F2] text-[#B91C1C] border border-[#FECACA]'
                  }`}
                >
                  {isLoadingMeta
                    ? 'Counting matching leads...'
                    : `${matchingCount} ${matchingCount === 1 ? 'lead' : 'leads'} match`}
                </span>
              )}
            </div>
          </div>
        </fieldset>

        {/* Section 2: Data Scope & Related Records */}
        <fieldset className="rounded-[8px] border border-[#E5E7EB] bg-white p-4 space-y-3.5">
          <legend className="text-[12px] font-semibold uppercase tracking-wider text-[#374151] px-1">
            2. Fields & Related Records
          </legend>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <label
              className={`rounded-[6px] border px-3.5 py-2.5 flex items-start gap-2.5 cursor-pointer transition-colors ${
                mode === 'all'
                  ? 'border-[#0A66FF] bg-[#EFF6FF]/60'
                  : 'border-[#E5E7EB] bg-white hover:bg-[#F9FAFB]'
              }`}
            >
              <input
                type="radio"
                name="export-mode"
                value="all"
                checked={mode === 'all'}
                onChange={() => {
                  setMode('all')
                  setExportError(null)
                }}
                className="mt-0.5 h-4 w-4 text-[#0A66FF]"
              />
              <div>
                <div className="text-[13px] font-semibold text-[#111827]">
                  All available lead data
                </div>
                <div className="text-[11.5px] text-[#6B7280] mt-0.5">
                  Includes all contact, profile, pipeline, payment, location, and related history logs.
                </div>
              </div>
            </label>

            <label
              className={`rounded-[6px] border px-3.5 py-2.5 flex items-start gap-2.5 cursor-pointer transition-colors ${
                mode === 'custom'
                  ? 'border-[#0A66FF] bg-[#EFF6FF]/60'
                  : 'border-[#E5E7EB] bg-white hover:bg-[#F9FAFB]'
              }`}
            >
              <input
                type="radio"
                name="export-mode"
                value="custom"
                checked={mode === 'custom'}
                onChange={() => {
                  setMode('custom')
                  setExportError(null)
                }}
                className="mt-0.5 h-4 w-4 text-[#0A66FF]"
              />
              <div>
                <div className="text-[13px] font-semibold text-[#111827]">
                  Selected fields & categories
                </div>
                <div className="text-[11.5px] text-[#6B7280] mt-0.5">
                  Choose specific columns and pick which related logs to include ({selectedFields.size} selected).
                </div>
              </div>
            </label>
          </div>

          {mode === 'custom' && categories.length > 0 && (
            <div className="space-y-3 pt-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[12px] text-[#4B5563]">
                  Selected <strong className="text-[#111827]">{selectedFields.size}</strong> of{' '}
                  {allFieldKeys.length} available fields
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedFields(new Set(allFieldKeys))}
                    className="te-btn rounded-[5px] border border-[#D1D5DB] bg-white px-2.5 py-1 text-[11.5px] font-medium text-[#111827] hover:bg-[#F9FAFB] cursor-pointer"
                  >
                    Select all
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedFields(new Set(scalarFieldKeys))}
                    className="te-btn rounded-[5px] border border-[#D1D5DB] bg-white px-2.5 py-1 text-[11.5px] font-medium text-[#111827] hover:bg-[#F9FAFB] cursor-pointer"
                  >
                    Lead fields only
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedFields(new Set())}
                    className="te-btn rounded-[5px] border border-[#D1D5DB] bg-white px-2.5 py-1 text-[11.5px] font-medium text-[#6B7280] hover:bg-[#F9FAFB] cursor-pointer"
                  >
                    Clear all
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {categories.map((category) => {
                  const categoryKeys = category.fields.map((f) => f.key)
                  const selectedInCat = categoryKeys.filter((k) => selectedFields.has(k)).length
                  const allInCat = selectedInCat === categoryKeys.length && categoryKeys.length > 0

                  return (
                    <div
                      key={category.key}
                      className="rounded-[6px] border border-[#E5E7EB] bg-[#F9FAFB] p-3 space-y-2"
                    >
                      <div className="flex items-start justify-between gap-2 border-b border-[#E5E7EB] pb-2">
                        <div>
                          <div className="text-[12.5px] font-semibold text-[#111827]">
                            {category.label}
                          </div>
                          <div className="text-[11px] text-[#6B7280]">{category.description}</div>
                        </div>
                        <button
                          type="button"
                          onClick={() => toggleCategory(category)}
                          className="te-btn shrink-0 text-[11.5px] font-medium text-[#0A66FF] hover:underline cursor-pointer"
                        >
                          {allInCat ? 'Unselect all' : `Select all (${selectedInCat}/${categoryKeys.length})`}
                        </button>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-3 gap-y-1.5">
                        {category.fields.map((field) => {
                          const checked = selectedFields.has(field.key)
                          return (
                            <label
                              key={field.key}
                              title={field.description ?? undefined}
                              className="inline-flex items-start gap-2 text-[12px] text-[#1F2937] cursor-pointer select-none"
                            >
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={() => toggleField(field.key)}
                                className="mt-0.5 h-3.5 w-3.5 rounded border-[#D1D5DB] text-[#0A66FF] focus:ring-[#0A66FF]"
                              />
                              <span className="leading-snug">
                                {field.label}
                                {field.is_related && (
                                  <span className="ml-1 inline-block rounded bg-[#EFF6FF] px-1 py-0.2 text-[10px] font-medium text-[#1D4ED8]">
                                    log
                                  </span>
                                )}
                              </span>
                            </label>
                          )
                        })}
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {/* Explicit Related Records Inclusion Indicator */}
          <div className="rounded-[6px] border border-[#E5E7EB] bg-[#F8FAFC] px-3 py-2 flex flex-wrap items-center gap-1.5 text-[12px]">
            <span className="font-semibold text-[#374151]">Related records included:</span>
            {includedRelatedFields.length > 0 ? (
              includedRelatedFields.map((rel) => (
                <span
                  key={rel.key}
                  className="inline-flex items-center rounded-[4px] border border-[#DBEAFE] bg-[#EFF6FF] px-2 py-0.5 text-[11px] font-medium text-[#1E40AF]"
                >
                  {rel.label}
                </span>
              ))
            ) : (
              <span className="text-[#6B7280]">None (core lead fields only)</span>
            )}
          </div>
        </fieldset>

        {/* Section 3: File Format */}
        <fieldset className="rounded-[8px] border border-[#E5E7EB] bg-white p-4 space-y-2.5">
          <legend className="text-[12px] font-semibold uppercase tracking-wider text-[#374151] px-1">
            3. File Format
          </legend>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
            {FORMAT_DETAILS.map((item) => {
              const active = format === item.id
              return (
                <label
                  key={item.id}
                  className={`rounded-[6px] border px-3 py-2.5 flex flex-col gap-1 cursor-pointer transition-colors ${
                    active
                      ? 'border-[#0A66FF] bg-[#EFF6FF]/60'
                      : 'border-[#E5E7EB] bg-white hover:bg-[#F9FAFB]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[#111827]">
                      <input
                        type="radio"
                        name="export-format"
                        value={item.id}
                        checked={active}
                        onChange={() => {
                          setFormat(item.id)
                          setExportSuccess(null)
                        }}
                        className="h-3.5 w-3.5 text-[#0A66FF]"
                      />
                      {item.label}
                    </span>
                    <span className="rounded bg-[#F3F4F6] px-1.5 py-0.5 font-mono text-[10.5px] font-semibold text-[#374151]">
                      {item.ext}
                    </span>
                  </div>
                  <span className="text-[11px] text-[#6B7280] leading-snug">
                    {item.description}
                  </span>
                </label>
              )
            })}
          </div>
        </fieldset>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-3.5 border-t border-[#E5E7EB] bg-[#F9FAFB]">
        <div className="text-[12px] text-[#6B7280]">
          {mode === 'custom' && customFieldCount === 0
            ? 'Select at least one field to export.'
            : matchingCount === 0 && !isLoadingMeta
              ? 'No matching leads found for these filters.'
              : `Ready to export ${matchingCount} ${matchingCount === 1 ? 'lead' : 'leads'} as ${format.toUpperCase()}.`}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onClose}
            className="te-btn rounded-[6px] border border-[#D1D5DB] bg-white px-4 py-2 text-[13px] font-medium text-[#374151] hover:bg-[#F3F4F6] cursor-pointer"
          >
            Close
          </button>
          <button
            type="button"
            disabled={!canDownload}
            onClick={handleExportDownload}
            className="te-btn te-btn-accent rounded-[6px] bg-[#0A66FF] px-4 py-2 text-[13px] font-semibold text-white inline-flex items-center gap-2 hover:bg-[#0855D6] disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
          >
            <DownloadIcon className="h-4 w-4" />
            <span>{isExporting ? 'Generating Export...' : `Download ${format.toUpperCase()}`}</span>
          </button>
        </div>
      </div>
    </div>
  )
}

export function ExportDataModal({ open, onClose }: ExportDataModalProps) {
  const titleId = useId()
  if (!open) return null

  return (
    <ModalDialog open={open} onClose={onClose} titleId={titleId} maxWidthClass="max-w-[920px]">
      <ExportDataBody titleId={titleId} onClose={onClose} />
    </ModalDialog>
  )
}
