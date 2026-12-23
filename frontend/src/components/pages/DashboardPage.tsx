import { useEffect, useState } from 'react'
import { getDashboardAnalytics } from '../../api/dashboard'
import {
  DATE_PRESET_OPTIONS,
  DEFAULT_DASHBOARD_FILTER_STATE,
  type DashboardAnalyticsResponse,
  type DashboardFilterState,
  type DateRangePreset,
  type TrendGranularity,
} from '../../types/dashboard'
import type { LeadStatus } from '../../types/lead'
import { formatCount, formatRate } from '../../utils/currency'
import { formatDisplayDateTime } from '../../utils/datetime'
import { getErrorMessage } from '../../utils/errors'
import {
  CalendarIcon,
  CloseIcon,
  FileTextIcon,
  FilterIcon,
  InfoIcon,
  RefreshIcon,
} from '../common/Icons'
import type { NavFilter } from '../panes/StatusNavRail'
import { CourseServiceSection } from '../dashboard/CourseServiceSection'
import {
  GeographicalAnalyticsCard,
  GrowthTrendChart,
  LeadAgeingCard,
  SourceAnalyticsCard,
  StatusDonutChart,
} from '../dashboard/DashboardCharts'
import {
  ActiveFilterChips,
  DashboardFilterPanel,
} from '../dashboard/DashboardFilterPanel'
import { FinancialAndTeamSection } from '../dashboard/FinancialAndTeamSection'
import { FollowUpAndQualitySection } from '../dashboard/FollowUpAndQualitySection'
import { ManagementReportModal } from '../modals/ManagementReportModal'

interface DashboardPageProps {
  isSystemAdmin: boolean
  filters: DashboardFilterState
  onChangeFilters: (next: DashboardFilterState) => void
  onNavigateToLeads: (filter?: NavFilter, ownerId?: string) => void
  onOpenLeadFromDashboard: (leadId: string) => void
}

interface KpiDescriptor {
  id: string
  label: string
  value: string
  tooltip: string
  subtext: string
  deltaPct?: number | null
  deltaHigherIsGood?: boolean
  onClick?: () => void
}

export function DashboardPage({
  isSystemAdmin,
  filters,
  onChangeFilters,
  onNavigateToLeads,
  onOpenLeadFromDashboard,
}: DashboardPageProps) {
  const [reloadNonce, setReloadNonce] = useState(0)
  const [isFiltersExpanded, setIsFiltersExpanded] = useState(false)
  const [isReportModalOpen, setIsReportModalOpen] = useState(false)
  const [activeTooltipId, setActiveTooltipId] = useState<string | null>(null)
  const [state, setState] = useState<{
    data: DashboardAnalyticsResponse | null
    error: string | null
    queryKey: string
    lastUpdatedIso: string | null
  }>({
    data: null,
    error: null,
    queryKey: '',
    lastUpdatedIso: null,
  })

  const clientTimeZone =
    typeof Intl !== 'undefined'
      ? Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata'
      : 'Asia/Kolkata'

  const currentQueryKey = `${JSON.stringify(filters)}|${clientTimeZone}|${reloadNonce}`
  const isLoading = state.queryKey !== currentQueryKey

  useEffect(() => {
    const controller = new AbortController()
    const keyForFetch = currentQueryKey

    getDashboardAnalytics(filters, clientTimeZone, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        setState({
          data: res,
          error: null,
          queryKey: keyForFetch,
          lastUpdatedIso: new Date().toISOString(),
        })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setState((prev) => ({
          ...prev,
          error: getErrorMessage(err, 'Unable to load dashboard analytics.'),
          queryKey: keyForFetch,
        }))
      })

    return () => controller.abort()
  }, [currentQueryKey, filters, clientTimeZone])

  const hasNonDefaultFilters =
    filters.datePreset !== DEFAULT_DASHBOARD_FILTER_STATE.datePreset ||
    Boolean(filters.customStartDate) ||
    Boolean(filters.customEndDate) ||
    filters.statuses.length > 0 ||
    filters.ownerIds.length > 0 ||
    filters.sources.length > 0 ||
    filters.serviceTypes.length > 0 ||
    filters.courses.length > 0 ||
    filters.corporateServices.length > 0 ||
    filters.followUpStatuses.length > 0 ||
    filters.cities.length > 0 ||
    filters.states.length > 0 ||
    filters.paymentStatuses.length > 0

  const data = state.data
  const kpis = data?.kpis

  const kpiCards: KpiDescriptor[] = kpis
    ? [
        {
          id: 'total_leads',
          label: 'Total Leads',
          value: formatCount(kpis.total_leads),
          tooltip:
            'Distinct non-archived leads matching the selected Lead Creation Date and filters.',
          subtext: kpis.period_comparison.comparison_available
            ? `Prior period (${kpis.period_comparison.previous_label}): ${formatCount(kpis.period_comparison.leads_created_previous)}`
            : 'All matching active leads',
          deltaPct: kpis.period_comparison.leads_created_delta_pct,
          deltaHigherIsGood: true,
          onClick: () => onNavigateToLeads({ type: 'all' }),
        },
        {
          id: 'new_leads',
          label: 'New Leads',
          value: formatCount(kpis.new_leads),
          tooltip: 'Matching leads currently in New Leads status.',
          subtext:
            kpis.total_leads > 0
              ? `${((kpis.new_leads / kpis.total_leads) * 100).toFixed(1)}% of matching leads`
              : 'No matching leads',
          onClick: () => onNavigateToLeads({ type: 'status', status: 'New Leads' }),
        },
        {
          id: 'interested_leads',
          label: 'Interested Leads',
          value: formatCount(kpis.interested_leads),
          tooltip: 'Matching leads currently in Interested status.',
          subtext:
            kpis.total_leads > 0
              ? `${((kpis.interested_leads / kpis.total_leads) * 100).toFixed(1)}% of matching leads`
              : 'No matching leads',
          onClick: () => onNavigateToLeads({ type: 'status', status: 'Interested' }),
        },
        {
          id: 'prospects_leads',
          label: 'Prospects',
          value: formatCount(kpis.prospects_leads),
          tooltip: 'Matching leads currently in Prospects status.',
          subtext:
            kpis.total_leads > 0
              ? `${((kpis.prospects_leads / kpis.total_leads) * 100).toFixed(1)}% of matching leads`
              : 'No matching leads',
          onClick: () => onNavigateToLeads({ type: 'status', status: 'Prospects' }),
        },
        {
          id: 'enrolled_leads',
          label: 'Enrolled Leads',
          value: formatCount(kpis.enrolled_leads),
          tooltip: 'Matching leads currently in Enrolled status.',
          subtext: kpis.period_comparison.comparison_available
            ? `Prior cohort: ${formatCount(kpis.period_comparison.enrolled_cohort_previous)} enrolled`
            : 'Current enrolled count',
          deltaPct: kpis.period_comparison.enrolled_cohort_delta_pct,
          deltaHigherIsGood: true,
          onClick: () => onNavigateToLeads({ type: 'status', status: 'Enrolled' }),
        },
        {
          id: 'enrolment_rate',
          label: 'Enrolment Rate',
          value: formatRate(kpis.enrolment_rate),
          tooltip: 'Enrolled Leads divided by Total Matching Leads, multiplied by 100.',
          subtext:
            kpis.total_leads > 0
              ? `${formatCount(kpis.enrolled_leads)} of ${formatCount(kpis.total_leads)} leads`
              : 'Denominator is zero',
          onClick: () => onNavigateToLeads({ type: 'status', status: 'Enrolled' }),
        },
        {
          id: 'overdue_follow_ups',
          label: 'Overdue Follow-ups',
          value: formatCount(kpis.overdue_follow_ups),
          tooltip:
            'Matching leads whose next follow-up timestamp is earlier than current time.',
          subtext: `${formatCount(kpis.unscheduled_follow_ups)} unscheduled overall`,
          onClick: () => onNavigateToLeads({ type: 'overdue' }),
        },
        {
          id: 'due_today_follow_ups',
          label: 'Follow-ups Due Today',
          value: formatCount(kpis.due_today_follow_ups),
          tooltip:
            'Matching leads with follow-ups scheduled on the current local calendar day (includes any overdue follow-ups scheduled earlier today).',
          subtext:
            kpis.due_today_overdue_overlap > 0
              ? `Includes ${kpis.due_today_overdue_overlap} overdue earlier today`
              : `${formatCount(kpis.due_next_7_days_follow_ups)} due in next 7 days`,
          onClick: () => onNavigateToLeads({ type: 'upcoming' }),
        },
      ]
    : []

  return (
    <main className="te-dash-page te-page flex-1 min-h-0 overflow-y-auto">
      <div className="max-w-[1480px] mx-auto px-4 sm:px-6 py-4 sm:py-5 space-y-4">
        {/* Dashboard Header */}
        <section
          aria-label="Dashboard controls"
          className="te-dash-surface rounded-xl border p-4 space-y-3"
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1 min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="te-dash-text-primary text-[19px] sm:text-[21px] font-semibold tracking-[-0.02em]">
                  Analytics Dashboard
                </h1>
                <span className="te-dash-chip rounded-md border px-2 py-0.5 text-[11px] font-medium">
                  {data?.scope_label ??
                    (isSystemAdmin ? 'System-Wide Leads (Admin)' : 'My Owned & Shared Leads')}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] te-dash-text-muted">
                <span>
                  Last updated:{' '}
                  <strong className="te-dash-text-secondary font-medium tabular-nums">
                    {state.lastUpdatedIso
                      ? formatDisplayDateTime(state.lastUpdatedIso)
                      : 'Loading...'}
                  </strong>
                </span>
                <span aria-hidden="true">•</span>
                <span>
                  Timezone:{' '}
                  <strong className="te-dash-text-secondary font-medium">
                    {data?.timezone ?? clientTimeZone}
                  </strong>
                </span>
                <span aria-hidden="true">•</span>
                <span>
                  Date Basis:{' '}
                  <strong className="te-dash-text-secondary font-medium">
                    {data?.date_basis ?? 'Lead Creation Date'}
                  </strong>
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex items-center gap-1.5">
                <label htmlFor="dash-date-preset" className="sr-only">
                  Lead Creation Date range
                </label>
                <div className="relative flex items-center">
                  <CalendarIcon className="h-3.5 w-3.5 te-dash-text-muted absolute left-2.5 pointer-events-none" />
                  <select
                    id="dash-date-preset"
                    value={filters.datePreset}
                    onChange={(e) =>
                      onChangeFilters({
                        ...filters,
                        datePreset: e.target.value as DateRangePreset,
                      })
                    }
                    className="te-dash-input h-8.5 rounded-lg border pl-8 pr-6 text-[12.5px] font-medium cursor-pointer"
                  >
                    {DATE_PRESET_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        Created: {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <button
                type="button"
                aria-expanded={isFiltersExpanded}
                onClick={() => setIsFiltersExpanded((prev) => !prev)}
                className="te-btn te-dash-input h-8.5 rounded-lg border px-3 text-[12.5px] font-medium inline-flex items-center gap-1.5 hover:opacity-90 cursor-pointer"
              >
                <FilterIcon className="h-3.5 w-3.5" />
                <span>Filters</span>
              </button>

              {hasNonDefaultFilters && (
                <button
                  type="button"
                  onClick={() => onChangeFilters(DEFAULT_DASHBOARD_FILTER_STATE)}
                  className="te-btn te-dash-input h-8.5 rounded-lg border px-2.5 text-[12px] font-medium inline-flex items-center gap-1 hover:opacity-90 cursor-pointer"
                >
                  <CloseIcon className="h-3.5 w-3.5" />
                  <span>Clear all</span>
                </button>
              )}

              <button
                type="button"
                onClick={() => setReloadNonce((n) => n + 1)}
                disabled={isLoading}
                className="te-btn te-dash-input h-8.5 rounded-lg border px-3 text-[12.5px] font-medium inline-flex items-center gap-1.5 hover:opacity-90 disabled:opacity-60 cursor-pointer"
              >
                <RefreshIcon className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
                <span>Refresh</span>
              </button>

              {isSystemAdmin && (
                <button
                  type="button"
                  onClick={() => setIsReportModalOpen(true)}
                  className="te-btn te-btn-accent h-8.5 rounded-lg px-3.5 text-[12.5px] font-semibold inline-flex items-center gap-1.5 bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] text-white shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 cursor-pointer"
                >
                  <FileTextIcon className="h-3.5 w-3.5" />
                  <span>Download Report</span>
                </button>
              )}
            </div>
          </div>

          {isFiltersExpanded && (
            <DashboardFilterPanel
              key={JSON.stringify(filters)}
              isAdmin={isSystemAdmin}
              options={data?.filter_options}
              appliedFilters={filters}
              onApply={(next) => {
                onChangeFilters(next)
                setIsFiltersExpanded(false)
              }}
              onReset={() => onChangeFilters(DEFAULT_DASHBOARD_FILTER_STATE)}
            />
          )}

          <ActiveFilterChips
            filters={filters}
            options={data?.filter_options}
            isAdmin={isSystemAdmin}
            onChangeFilters={onChangeFilters}
          />
        </section>

        {state.error && (
          <div
            role="alert"
            className="rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[13px] text-[#B91C1C] flex items-center justify-between gap-3"
          >
            <span>{state.error}</span>
            <button
              type="button"
              onClick={() => setReloadNonce((n) => n + 1)}
              className="rounded-md border border-[#FECACA] bg-white px-2.5 py-1 text-[12px] font-semibold text-[#B91C1C] cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}

        {/* Section 3.1: 8 Overview KPI Cards */}
        <section aria-label="Overview KPIs">
          {isLoading && !data ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {Array.from({ length: 8 }).map((_, i) => (
                <div key={i} className="te-dash-surface rounded-xl border p-4 space-y-2.5">
                  <div className="te-dash-skeleton h-3.5 w-28 rounded" />
                  <div className="te-dash-skeleton h-7 w-20 rounded" />
                  <div className="te-dash-skeleton h-3 w-36 rounded" />
                </div>
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {kpiCards.map((card) => {
                const hasDelta =
                  typeof card.deltaPct === 'number' && !Number.isNaN(card.deltaPct)
                const isPositiveTrend =
                  hasDelta &&
                  ((card.deltaHigherIsGood ?? true)
                    ? (card.deltaPct as number) >= 0
                    : (card.deltaPct as number) <= 0)
                const showTooltip = activeTooltipId === card.id

                return (
                  <article
                    key={card.id}
                    className="te-dash-surface relative rounded-xl border p-4 flex flex-col justify-between gap-2 transition-colors hover:border-[#94A3B8]/60"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={card.onClick}
                        className="te-btn text-[12.5px] font-medium te-dash-text-secondary hover:te-dash-text-primary text-left cursor-pointer"
                      >
                        {card.label}
                      </button>

                      <button
                        type="button"
                        aria-label={`${card.label} definition`}
                        aria-expanded={showTooltip}
                        onClick={() =>
                          setActiveTooltipId((prev) => (prev === card.id ? null : card.id))
                        }
                        onMouseEnter={() => setActiveTooltipId(card.id)}
                        onMouseLeave={() =>
                          setActiveTooltipId((prev) => (prev === card.id ? null : prev))
                        }
                        className="te-btn te-dash-text-muted hover:te-dash-text-primary p-0.5 rounded cursor-pointer shrink-0"
                      >
                        <InfoIcon className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    {showTooltip && (
                      <div
                        role="tooltip"
                        className="te-dash-surface absolute right-3 top-10 z-20 max-w-[260px] rounded-lg border p-2.5 shadow-md text-[11.5px] te-dash-text-secondary"
                      >
                        {card.tooltip}
                      </div>
                    )}

                    <div className="flex items-baseline justify-between gap-2">
                      <button
                        type="button"
                        onClick={card.onClick}
                        className="te-btn text-[24px] font-semibold tabular-nums tracking-[-0.02em] te-dash-text-primary hover:opacity-80 text-left cursor-pointer"
                      >
                        {card.value}
                      </button>

                      {hasDelta && (
                        <span
                          className={`rounded-md px-1.5 py-0.5 text-[11px] font-semibold tabular-nums ${
                            isPositiveTrend
                              ? 'bg-[#ECFDF5] text-[#047857]'
                              : 'bg-[#FEF2F2] text-[#B91C1C]'
                          }`}
                        >
                          {(card.deltaPct as number) > 0 ? '+' : ''}
                          {(card.deltaPct as number).toFixed(1)}%
                        </span>
                      )}
                    </div>

                    <p className="text-[11.5px] te-dash-text-muted leading-snug">
                      {card.subtext}
                    </p>
                  </article>
                )
              })}
            </div>
          )}
        </section>

        {data && (
          <>
            {/* Row 2: Lead Growth Trend + Status Distribution Donut */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <div className="lg:col-span-7">
                <GrowthTrendChart
                  growthTrend={data.growth_trend}
                  onChangeGranularity={(granularity: TrendGranularity) =>
                    onChangeFilters({ ...filters, granularity })
                  }
                />
              </div>
              <div className="lg:col-span-5">
                <StatusDonutChart
                  items={data.status_distribution}
                  totalLeads={data.kpis.total_leads}
                  onSelectStatus={(status) =>
                    onNavigateToLeads({ type: 'status', status: status as LeadStatus })
                  }
                />
              </div>
            </div>

            {/* Row 3: Lead Source Analytics & Lead Ageing */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <div className="lg:col-span-7">
                <SourceAnalyticsCard
                  items={data.source_analytics}
                  onSelectSource={(sourceKey) =>
                    onChangeFilters({
                      ...filters,
                      sources: filters.sources.includes(sourceKey)
                        ? filters.sources
                        : [...filters.sources, sourceKey],
                    })
                  }
                />
              </div>
              <div className="lg:col-span-5">
                <LeadAgeingCard ageing={data.lead_ageing} />
              </div>
            </div>

            {/* Row 4: Course & Service Analytics */}
            <CourseServiceSection
              data={data.course_and_service_analytics}
              onSelectCourse={(courseName) =>
                onChangeFilters({
                  ...filters,
                  courses: filters.courses.includes(courseName)
                    ? filters.courses
                    : [...filters.courses, courseName],
                })
              }
              onSelectServiceType={(svcType) =>
                onChangeFilters({
                  ...filters,
                  serviceTypes: filters.serviceTypes.includes(svcType)
                    ? filters.serviceTypes
                    : [...filters.serviceTypes, svcType],
                })
              }
            />

            {/* Row 5: Follow-Up Analytics & Data Quality */}
            <FollowUpAndQualitySection
              followUp={data.follow_up_analytics}
              quality={data.data_quality}
              totalLeads={data.kpis.total_leads}
              onOpenLead={onOpenLeadFromDashboard}
            />

            {/* Row 6: Geographical Analytics */}
            <GeographicalAnalyticsCard
              geo={data.geographical}
              onSelectLocationFilter={(kind, key) => {
                if (kind === 'city') {
                  onChangeFilters({
                    ...filters,
                    cities: filters.cities.includes(key)
                      ? filters.cities
                      : [...filters.cities, key],
                  })
                } else {
                  onChangeFilters({
                    ...filters,
                    states: filters.states.includes(key)
                      ? filters.states
                      : [...filters.states, key],
                  })
                }
              }}
            />

            {/* Row 7 (Admin Only): Financial Overview & Team Performance */}
            {isSystemAdmin && data.financial_analytics && data.team_performance && (
              <FinancialAndTeamSection
                financial={data.financial_analytics}
                team={data.team_performance}
                onInvestigateMember={(memberUserId) =>
                  onNavigateToLeads({ type: 'all' }, memberUserId)
                }
              />
            )}
          </>
        )}
      </div>

      {isSystemAdmin && (
        <ManagementReportModal
          open={isReportModalOpen}
          initialFilters={filters}
          timeZone={data?.timezone ?? clientTimeZone}
          onClose={() => setIsReportModalOpen(false)}
        />
      )}
    </main>
  )
}
