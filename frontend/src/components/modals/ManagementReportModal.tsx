import { useEffect, useId, useMemo, useState } from 'react'
import { downloadManagementReportPdf, getDashboardAnalytics } from '../../api/dashboard'
import {
  DATE_PRESET_OPTIONS,
  type DashboardAnalyticsResponse,
  type DashboardFilterState,
  type DateRangePreset,
  type FollowUpFilterOption,
  type ManagementReportSectionKey,
  type ManagementReportType,
} from '../../types/dashboard'
import { getErrorMessage } from '../../utils/errors'
import { CloseIcon, FileTextIcon } from '../common/Icons'
import { ModalDialog } from '../common/ModalDialog'

interface ManagementReportModalProps {
  open: boolean
  initialFilters: DashboardFilterState
  timeZone: string
  onClose: () => void
}

const REPORT_TYPES: ReadonlyArray<{
  id: ManagementReportType
  label: string
  sections: ManagementReportSectionKey[]
}> = [
  {
    id: 'complete',
    label: 'Complete Management Report',
    sections: [
      'executive_summary',
      'kpi_overview',
      'lead_growth',
      'status_distribution',
      'lead_source',
      'course_service',
      'follow_up',
      'team_performance',
      'financial_overview',
      'geographical',
      'data_quality',
    ],
  },
  {
    id: 'executive',
    label: 'Executive Summary',
    sections: ['executive_summary', 'kpi_overview', 'status_distribution', 'financial_overview'],
  },
  {
    id: 'lead_analytics',
    label: 'Lead Analytics Report',
    sections: ['kpi_overview', 'lead_growth', 'status_distribution', 'geographical', 'data_quality'],
  },
  {
    id: 'lead_source',
    label: 'Lead Source Report',
    sections: ['executive_summary', 'kpi_overview', 'lead_source'],
  },
  {
    id: 'course_service',
    label: 'Course and Service Report',
    sections: ['executive_summary', 'kpi_overview', 'course_service'],
  },
  {
    id: 'follow_up',
    label: 'Follow-up Report',
    sections: ['executive_summary', 'kpi_overview', 'follow_up', 'data_quality'],
  },
  {
    id: 'team_performance',
    label: 'Team Performance Report',
    sections: ['executive_summary', 'kpi_overview', 'team_performance'],
  },
  {
    id: 'financial',
    label: 'Financial Report',
    sections: ['executive_summary', 'kpi_overview', 'financial_overview'],
  },
  {
    id: 'custom',
    label: 'Custom Report',
    sections: ['executive_summary', 'kpi_overview'],
  },
]

const REPORT_SECTIONS: ReadonlyArray<{
  key: ManagementReportSectionKey
  label: string
  hint: string
}> = [
  { key: 'executive_summary', label: 'Executive Summary', hint: 'Key operational highlights from live data' },
  { key: 'kpi_overview', label: 'KPI Overview', hint: '8-metric snapshot grid' },
  { key: 'lead_growth', label: 'Lead Growth', hint: 'Vector chart grouped by selected granularity' },
  { key: 'status_distribution', label: 'Status Distribution', hint: 'Canonical status chart & percentages' },
  { key: 'lead_source', label: 'Lead Source Performance', hint: 'Acquisition sources, enrolments & rates' },
  { key: 'course_service', label: 'Course & Service Performance', hint: 'Training courses & corporate demand' },
  { key: 'follow_up', label: 'Follow-up Analysis', hint: 'Queues, overlaps & open lead ageing' },
  { key: 'team_performance', label: 'Team Performance', hint: 'Owner-attributed metrics table' },
  { key: 'financial_overview', label: 'Financial Overview', hint: 'Cumulative fees, collected & outstanding' },
  { key: 'geographical', label: 'Geographical Analysis', hint: 'Top cities and states breakdown' },
  { key: 'data_quality', label: 'Data Quality', hint: 'Missing fields, staleness & activity counts' },
  { key: 'detailed_leads', label: 'Detailed Lead Listing', hint: 'Optional appendix table (off by default)' },
]

function SingleSelectFilter({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: string
  options: Array<{ value: string; label: string }>
  onChange: (val: string) => void
}) {
  const id = useId()
  return (
    <div>
      <label htmlFor={id} className="block text-[11.5px] font-medium text-[#374151] mb-1">
        {label}
      </label>
      <select
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full h-8.5 rounded-md border border-[#D1D5DB] bg-white px-2 text-[12px] text-[#111827] focus:border-[#0A66FF] focus:outline-none"
      >
        <option value="">All</option>
        {options.map((opt) => (
          <option key={opt.value} value={opt.value}>
            {opt.label}
          </option>
        ))}
      </select>
    </div>
  )
}

function ManagementReportBody({
  titleId,
  initialFilters,
  timeZone,
  onClose,
}: {
  titleId: string
  initialFilters: DashboardFilterState
  timeZone: string
  onClose: () => void
}) {
  const typeSelectId = useId()
  const presetSelectId = useId()

  const [reportType, setReportType] = useState<ManagementReportType>('complete')
  const [selectedSections, setSelectedSections] = useState<Set<ManagementReportSectionKey>>(
    () => new Set(REPORT_TYPES[0].sections),
  )

  const [reportFilters, setReportFilters] = useState<DashboardFilterState>(() => ({
    ...initialFilters,
    statuses: [...initialFilters.statuses],
    ownerIds: [...initialFilters.ownerIds],
    sources: [...initialFilters.sources],
    serviceTypes: [...initialFilters.serviceTypes],
    courses: [...initialFilters.courses],
    corporateServices: [...initialFilters.corporateServices],
    followUpStatuses: [...initialFilters.followUpStatuses],
    cities: [...initialFilters.cities],
    states: [...initialFilters.states],
    paymentStatuses: [...initialFilters.paymentStatuses],
  }))

  const [previewState, setPreviewState] = useState<{
    key: string
    data: DashboardAnalyticsResponse | null
    error: string | null
  }>({
    key: '',
    data: null,
    error: null,
  })

  const [isGenerating, setIsGenerating] = useState(false)
  const [generateError, setGenerateError] = useState<string | null>(null)
  const [generateSuccess, setGenerateSuccess] = useState<string | null>(null)

  const previewKey = `${JSON.stringify(reportFilters)}|${timeZone}`
  const isCounting = previewState.key !== previewKey

  useEffect(() => {
    const controller = new AbortController()
    const keyForFetch = previewKey

    getDashboardAnalytics(reportFilters, timeZone, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        setPreviewState({ key: keyForFetch, data: res, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setPreviewState((prev) => ({
          key: keyForFetch,
          data: prev.data,
          error: getErrorMessage(err, 'Unable to preview matching leads.'),
        }))
      })

    return () => controller.abort()
  }, [previewKey, reportFilters, timeZone])

  const options = previewState.data?.filter_options
  const matchingCount = previewState.data?.kpis.total_leads ?? 0

  const orderedSections = useMemo(
    () => REPORT_SECTIONS.map((s) => s.key).filter((k) => selectedSections.has(k)),
    [selectedSections],
  )

  function handleChangeReportType(nextType: ManagementReportType) {
    setReportType(nextType)
    setGenerateError(null)
    setGenerateSuccess(null)
    const preset = REPORT_TYPES.find((r) => r.id === nextType)
    if (preset && nextType !== 'custom') {
      setSelectedSections(new Set(preset.sections))
    }
  }

  function handleToggleSection(key: ManagementReportSectionKey) {
    setGenerateError(null)
    setGenerateSuccess(null)
    setSelectedSections((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
    setReportType('custom')
  }

  async function handleGeneratePdf() {
    if (orderedSections.length === 0) {
      setGenerateError('Select at least one report section before generating the PDF.')
      return
    }
    setIsGenerating(true)
    setGenerateError(null)
    setGenerateSuccess(null)

    try {
      const filename = await downloadManagementReportPdf({
        report_type: reportType,
        sections: orderedSections,
        filters: {
          date_preset: reportFilters.datePreset,
          start_date:
            reportFilters.datePreset === 'custom' && reportFilters.customStartDate
              ? reportFilters.customStartDate
              : null,
          end_date:
            reportFilters.datePreset === 'custom' && reportFilters.customEndDate
              ? reportFilters.customEndDate
              : null,
          timezone: timeZone,
          granularity: reportFilters.granularity,
          statuses: reportFilters.statuses,
          owner_ids: reportFilters.ownerIds,
          sources: reportFilters.sources,
          service_types: reportFilters.serviceTypes,
          courses: reportFilters.courses,
          corporate_services: reportFilters.corporateServices,
          follow_up_statuses: reportFilters.followUpStatuses,
          cities: reportFilters.cities,
          states: reportFilters.states,
          payment_statuses: reportFilters.paymentStatuses,
        },
      })
      setGenerateSuccess(
        `Generated ${filename} (${matchingCount} ${matchingCount === 1 ? 'lead' : 'leads'}).`,
      )
    } catch (err) {
      setGenerateError(getErrorMessage(err, 'Failed to generate management PDF report.'))
    } finally {
      setIsGenerating(false)
    }
  }

  return (
    <div className="flex flex-col max-h-[90dvh]">
      <div className="flex items-start justify-between gap-3 px-6 py-4 border-b border-[#E5E7EB]">
        <div>
          <div className="flex items-center gap-2">
            <h2 id={titleId} className="text-[17px] font-semibold text-[#111827] tracking-[-0.02em]">
              Download Management Report (PDF)
            </h2>
            <span className="rounded-[4px] border border-[#BFDBFE] bg-[#EFF6FF] px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide text-[#0A66FF]">
              Admin Only
            </span>
          </div>
          <p className="mt-0.5 text-[12px] text-[#6B7280]">
            Configure an executive A4 report with vector charts and selectable text. Adjusting filters here does not alter your current Dashboard view.
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close report generator"
          className="te-btn h-8 w-8 rounded-[6px] inline-flex items-center justify-center text-[#6B7280] hover:bg-[#F3F4F6] hover:text-[#111827] cursor-pointer"
        >
          <CloseIcon className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">
        {generateError && (
          <div
            role="alert"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-[12.5px] text-[#B91C1C]"
          >
            {generateError}
          </div>
        )}

        {generateSuccess && (
          <div
            role="status"
            className="rounded-lg border border-[#BBF7D0] bg-[#F0FDF4] px-3.5 py-2.5 text-[12.5px] font-medium text-[#166534]"
          >
            {generateSuccess}
          </div>
        )}

        {/* Report Type & Live Matching Count */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end rounded-lg border border-[#E5E7EB] bg-[#F9FAFB] p-3.5">
          <div className="md:col-span-2">
            <label
              htmlFor={typeSelectId}
              className="block text-[12px] font-semibold text-[#374151] mb-1"
            >
              Report Type
            </label>
            <select
              id={typeSelectId}
              value={reportType}
              onChange={(e) => handleChangeReportType(e.target.value as ManagementReportType)}
              className="w-full h-9 rounded-md border border-[#D1D5DB] bg-white px-2.5 text-[13px] font-medium text-[#111827] focus:border-[#0A66FF] focus:outline-none"
            >
              {REPORT_TYPES.map((rt) => (
                <option key={rt.id} value={rt.id}>
                  {rt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="flex md:justify-end">
            <span
              data-testid="report-matching-count"
              className={`inline-flex items-center rounded-md border px-3 py-1.5 text-[12.5px] font-semibold ${
                previewState.error
                  ? 'bg-[#FEF2F2] text-[#B91C1C] border-[#FECACA]'
                  : matchingCount > 0
                    ? 'bg-[#EFF6FF] text-[#1D4ED8] border-[#BFDBFE]'
                    : 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]'
              }`}
            >
              {isCounting
                ? 'Counting matching leads...'
                : previewState.error
                  ? previewState.error
                  : `${matchingCount} ${matchingCount === 1 ? 'lead' : 'leads'} match`}
            </span>
          </div>
        </div>

        {/* Report Filters */}
        <fieldset className="rounded-lg border border-[#E5E7EB] bg-[#F9FAFB] p-3.5 space-y-3">
          <legend className="px-1 text-[11.5px] font-semibold uppercase tracking-wider text-[#374151]">
            Report Filters (Prepopulated from Dashboard)
          </legend>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
            <div>
              <label
                htmlFor={presetSelectId}
                className="block text-[11.5px] font-medium text-[#374151] mb-1"
              >
                Lead Creation Date
              </label>
              <select
                id={presetSelectId}
                value={reportFilters.datePreset}
                onChange={(e) =>
                  setReportFilters((prev) => ({
                    ...prev,
                    datePreset: e.target.value as DateRangePreset,
                  }))
                }
                className="w-full h-8.5 rounded-md border border-[#D1D5DB] bg-white px-2 text-[12px] text-[#111827] focus:border-[#0A66FF] focus:outline-none"
              >
                {DATE_PRESET_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            {reportFilters.datePreset === 'custom' && (
              <>
                <div>
                  <label className="block text-[11.5px] font-medium text-[#374151] mb-1">
                    Start Date
                  </label>
                  <input
                    type="date"
                    value={reportFilters.customStartDate}
                    onChange={(e) =>
                      setReportFilters((prev) => ({
                        ...prev,
                        customStartDate: e.target.value,
                      }))
                    }
                    className="w-full h-8.5 rounded-md border border-[#D1D5DB] bg-white px-2 text-[12px]"
                  />
                </div>
                <div>
                  <label className="block text-[11.5px] font-medium text-[#374151] mb-1">
                    End Date
                  </label>
                  <input
                    type="date"
                    value={reportFilters.customEndDate}
                    onChange={(e) =>
                      setReportFilters((prev) => ({
                        ...prev,
                        customEndDate: e.target.value,
                      }))
                    }
                    className="w-full h-8.5 rounded-md border border-[#D1D5DB] bg-white px-2 text-[12px]"
                  />
                </div>
              </>
            )}

            <SingleSelectFilter
              label="Lead Owner"
              value={reportFilters.ownerIds[0] ?? ''}
              options={(options?.owners ?? []).map((o) => ({ value: o.user_id, label: o.name }))}
              onChange={(val) =>
                setReportFilters((prev) => ({ ...prev, ownerIds: val ? [val] : [] }))
              }
            />

            <SingleSelectFilter
              label="Lead Status"
              value={reportFilters.statuses[0] ?? ''}
              options={(options?.statuses ?? []).map((s) => ({ value: s.value, label: s.label }))}
              onChange={(val) =>
                setReportFilters((prev) => ({ ...prev, statuses: val ? [val] : [] }))
              }
            />

            <SingleSelectFilter
              label="Lead Source"
              value={reportFilters.sources[0] ?? ''}
              options={(options?.sources ?? []).map((s) => ({ value: s.value, label: s.label }))}
              onChange={(val) =>
                setReportFilters((prev) => ({ ...prev, sources: val ? [val] : [] }))
              }
            />

            <SingleSelectFilter
              label="Service Type"
              value={reportFilters.serviceTypes[0] ?? ''}
              options={(options?.service_types ?? []).map((s) => ({ value: s.value, label: s.label }))}
              onChange={(val) =>
                setReportFilters((prev) => ({ ...prev, serviceTypes: val ? [val] : [] }))
              }
            />

            <SingleSelectFilter
              label="Course Name"
              value={reportFilters.courses[0] ?? ''}
              options={(options?.courses ?? []).map((c) => ({ value: c.value, label: c.label }))}
              onChange={(val) =>
                setReportFilters((prev) => ({ ...prev, courses: val ? [val] : [] }))
              }
            />

            <SingleSelectFilter
              label="Follow-up Status"
              value={reportFilters.followUpStatuses[0] ?? ''}
              options={[
                { value: 'overdue', label: 'Overdue' },
                { value: 'due_today', label: 'Due Today' },
                { value: 'due_next_7_days', label: 'Due Next 7 Days' },
                { value: 'upcoming', label: 'Upcoming' },
                { value: 'unscheduled', label: 'Unscheduled' },
              ]}
              onChange={(val) =>
                setReportFilters((prev) => ({
                  ...prev,
                  followUpStatuses: val ? [val as FollowUpFilterOption] : [],
                }))
              }
            />

            <SingleSelectFilter
              label="Payment Status"
              value={reportFilters.paymentStatuses[0] ?? ''}
              options={(options?.payment_statuses ?? []).map((p) => ({
                value: p.value,
                label: p.label,
              }))}
              onChange={(val) =>
                setReportFilters((prev) => ({ ...prev, paymentStatuses: val ? [val] : [] }))
              }
            />

            <SingleSelectFilter
              label="City"
              value={reportFilters.cities[0] ?? ''}
              options={(options?.cities ?? []).map((c) => ({ value: c.value, label: c.label }))}
              onChange={(val) =>
                setReportFilters((prev) => ({ ...prev, cities: val ? [val] : [] }))
              }
            />

            <SingleSelectFilter
              label="State"
              value={reportFilters.states[0] ?? ''}
              options={(options?.states ?? []).map((s) => ({ value: s.value, label: s.label }))}
              onChange={(val) =>
                setReportFilters((prev) => ({ ...prev, states: val ? [val] : [] }))
              }
            />
          </div>
        </fieldset>

        {/* Selectable Report Sections */}
        <fieldset className="rounded-lg border border-[#E5E7EB] bg-white p-3.5 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <legend className="px-1 text-[11.5px] font-semibold uppercase tracking-wider text-[#374151]">
              Report Sections ({orderedSections.length} selected)
            </legend>
            <div className="flex items-center gap-2 text-[11.5px]">
              <button
                type="button"
                onClick={() => {
                  setSelectedSections(new Set(REPORT_SECTIONS.map((s) => s.key)))
                  setReportType('custom')
                }}
                className="te-btn text-[#0A66FF] hover:underline cursor-pointer"
              >
                Include all
              </button>
              <span aria-hidden="true">·</span>
              <button
                type="button"
                onClick={() => {
                  setSelectedSections(new Set())
                  setReportType('custom')
                }}
                className="te-btn text-[#6B7280] hover:underline cursor-pointer"
              >
                Clear
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
            {REPORT_SECTIONS.map((sec) => {
              const checked = selectedSections.has(sec.key)
              return (
                <label
                  key={sec.key}
                  className={`rounded-md border px-2.5 py-2 flex items-start gap-2 text-[12px] cursor-pointer ${
                    checked
                      ? 'border-[#0A66FF] bg-[#EFF6FF]/45'
                      : 'border-[#E5E7EB] bg-[#F9FAFB]'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => handleToggleSection(sec.key)}
                    className="mt-0.5 h-3.5 w-3.5 rounded border-[#D1D5DB] text-[#0A66FF]"
                  />
                  <div>
                    <div className="font-medium text-[#111827] leading-tight">{sec.label}</div>
                    <div className="text-[10.5px] text-[#6B7280] leading-snug mt-0.5">
                      {sec.hint}
                    </div>
                  </div>
                </label>
              )
            })}
          </div>
        </fieldset>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-3.5 border-t border-[#E5E7EB] bg-[#F9FAFB]">
        <span className="text-[12px] text-[#6B7280]">
          {orderedSections.length === 0
            ? 'Select at least one section to generate PDF.'
            : `A4 Corporate PDF (${orderedSections.length} sections, ${matchingCount} matching leads)`}
        </span>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onClose}
            className="te-btn rounded-md border border-[#D1D5DB] bg-white px-4 py-2 text-[13px] font-medium text-[#374151] hover:bg-[#F3F4F6] cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={isGenerating || orderedSections.length === 0 || Boolean(previewState.error)}
            onClick={handleGeneratePdf}
            className="te-btn te-btn-accent rounded-md bg-[#0A66FF] px-4 py-2 text-[13px] font-semibold text-white inline-flex items-center gap-2 hover:bg-[#0855D6] disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
          >
            <FileTextIcon className="h-4 w-4" />
            <span>{isGenerating ? 'Generating PDF...' : 'Generate PDF'}</span>
          </button>
        </div>
      </div>
    </div>
  )
}

export function ManagementReportModal({
  open,
  initialFilters,
  timeZone,
  onClose,
}: ManagementReportModalProps) {
  const titleId = useId()
  if (!open) return null

  return (
    <ModalDialog open={open} onClose={onClose} titleId={titleId} maxWidthClass="max-w-[940px]">
      <ManagementReportBody
        titleId={titleId}
        initialFilters={initialFilters}
        timeZone={timeZone}
        onClose={onClose}
      />
    </ModalDialog>
  )
}
