import type { DashboardMetricsResponse } from '../../types/dashboard'
import { LEAD_STATUSES, type LeadStatus } from '../../types/lead'
import { ArchiveIcon, ClockAlertIcon, LayersIcon, RefreshIcon } from '../common/Icons'

export type NavFilter =
  | { type: 'all' }
  | { type: 'status'; status: LeadStatus }
  | { type: 'upcoming' }
  | { type: 'overdue' }
  | { type: 'archived' }

interface StatusNavRailProps {
  activeFilter: NavFilter
  onSelectFilter: (filter: NavFilter) => void
  metrics: DashboardMetricsResponse | null
  archivedTotal: number | null
  isMetricsLoading?: boolean
  metricsError?: string | null
  onRetryMetrics?: () => void
  variant?: 'sidebar' | 'strip'
}

const STATUS_DOT_COLOR: Record<LeadStatus, string> = {
  'New Leads': '#DB2777',
  'Call Back': '#D97706',
  Interested: '#0D9488',
  Prospects: '#7C3AED',
  Enrolled: '#15803D',
  'Not Interested': '#6B7280',
  'Wrong Number': '#DC2626',
}

function isNavSelected(active: NavFilter, candidate: NavFilter): boolean {
  if (active.type !== candidate.type) return false
  if (active.type === 'status' && candidate.type === 'status') {
    return active.status === candidate.status
  }
  return true
}

function formatCount(value: number | null | undefined, metricsAvailable: boolean): string {
  if (!metricsAvailable) return '—'
  if (typeof value === 'number') return String(value)
  return '0'
}

interface NavRowProps {
  label: string
  countText?: string
  selected: boolean
  onClick: () => void
  dotColor?: string
  icon?: 'all' | 'upcoming' | 'overdue' | 'archived'
  urgentCount?: boolean
}

function NavRow({
  label,
  countText,
  selected,
  onClick,
  dotColor,
  icon,
  urgentCount = false,
}: NavRowProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-current={selected ? 'page' : undefined}
      className={`te-btn te-nav-item group relative w-full flex items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-left text-[13px] transition-colors cursor-pointer ${
        selected
          ? 'te-nav-item-selected bg-[#EFF6FF] text-[#0A66FF] border-[#BFDBFE] font-semibold'
          : 'border-transparent text-[#1F2937] font-medium hover:bg-white hover:border-[#E5E7EB] hover:text-[#111827]'
      }`}
    >
      {selected && (
        <span
          className="te-nav-indicator absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r bg-[#0A66FF]"
          aria-hidden="true"
        />
      )}
      <span className="flex items-center gap-2 min-w-0">
        {dotColor && (
          <span
            className="h-2 w-2 rounded-full shrink-0"
            style={{ backgroundColor: dotColor }}
            aria-hidden="true"
          />
        )}
        {icon === 'all' && (
          <LayersIcon
            className={`h-3.5 w-3.5 shrink-0 ${selected ? 'text-[#0A66FF]' : 'text-[#4B5563]'}`}
          />
        )}
        {icon === 'upcoming' && <ClockAlertIcon className="h-3.5 w-3.5 shrink-0 text-[#B45309]" />}
        {icon === 'overdue' && <ClockAlertIcon className="h-3.5 w-3.5 shrink-0 text-[#DC2626]" />}
        {icon === 'archived' && (
          <ArchiveIcon
            className={`h-3.5 w-3.5 shrink-0 ${selected ? 'text-[#0A66FF]' : 'text-[#4B5563]'}`}
          />
        )}
        <span className="truncate">{label}</span>
      </span>

      {countText !== undefined && (
        <span
          className={`te-nav-count shrink-0 rounded-md border px-1.5 py-0.5 text-[11px] font-semibold tabular-nums ${
            urgentCount
              ? 'te-nav-count-urgent bg-[#FEF2F2] border-[#FECACA] text-[#B91C1C]'
              : selected
                ? 'te-nav-count-selected bg-white/95 border-[#BFDBFE] text-[#0A66FF]'
                : 'bg-white border-[#E5E7EB] text-[#4B5563]'
          }`}
        >
          {countText}
        </span>
      )}
    </button>
  )
}

export function StatusNavRail({
  activeFilter,
  onSelectFilter,
  metrics,
  archivedTotal,
  isMetricsLoading = false,
  metricsError = null,
  onRetryMetrics,
  variant = 'sidebar',
}: StatusNavRailProps) {
  const metricsAvailable = metrics !== null
  const overdueCount = metrics?.follow_up_metrics.overdue ?? 0

  if (variant === 'strip') {
    const stripItems: Array<{
      key: string
      label: string
      filter: NavFilter
      countText: string
      dotColor?: string
      urgent?: boolean
    }> = [
      {
        key: 'all',
        label: 'All Leads',
        filter: { type: 'all' },
        countText: formatCount(metrics?.lead_totals.total_active, metricsAvailable),
      },
      ...LEAD_STATUSES.map((status) => ({
        key: `status-${status}`,
        label: status,
        filter: { type: 'status', status } as NavFilter,
        countText: formatCount(metrics?.lead_totals.by_status[status], metricsAvailable),
        dotColor: STATUS_DOT_COLOR[status],
      })),
      {
        key: 'upcoming',
        label: 'Upcoming',
        filter: { type: 'upcoming' },
        countText: formatCount(metrics?.follow_up_metrics.upcoming, metricsAvailable),
      },
      {
        key: 'overdue',
        label: 'Overdue',
        filter: { type: 'overdue' },
        countText: formatCount(metrics?.follow_up_metrics.overdue, metricsAvailable),
        urgent: metricsAvailable && overdueCount > 0,
      },
      {
        key: 'archived',
        label: 'Archived',
        filter: { type: 'archived' },
        countText: archivedTotal !== null ? String(archivedTotal) : '—',
      },
    ]

    return (
      <nav
        aria-label="Lead Views and Pipeline Status"
        className="te-pane te-pane-strip w-full bg-[#FAFBFB] border-b border-[#E5E7EB] px-3 py-2 flex items-center gap-1.5 overflow-x-auto overscroll-x-contain shrink-0"
      >
        {metricsError && !isMetricsLoading && onRetryMetrics && (
          <button
            type="button"
            onClick={onRetryMetrics}
            className="te-btn shrink-0 inline-flex items-center gap-1 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-1 text-[11.5px] font-semibold text-[#B91C1C] cursor-pointer"
          >
            <RefreshIcon className="h-3 w-3" />
            Retry counts
          </button>
        )}

        {stripItems.map((item) => {
          const selected = isNavSelected(activeFilter, item.filter)
          return (
            <button
              key={item.key}
              type="button"
              onClick={() => onSelectFilter(item.filter)}
              aria-current={selected ? 'page' : undefined}
              className={`te-btn te-strip-item shrink-0 inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[12px] whitespace-nowrap transition-colors cursor-pointer ${
                selected
                  ? 'te-strip-item-selected bg-[#EFF6FF] border-[#0A66FF] text-[#0A66FF] font-semibold'
                  : item.urgent
                    ? 'bg-[#FEF2F2] border-[#FECACA] text-[#B91C1C] font-medium'
                    : 'bg-white border-[#E5E7EB] text-[#111827] font-medium hover:border-[#BFDBFE]'
              }`}
            >
              {item.dotColor && (
                <span
                  className="h-2 w-2 rounded-full shrink-0"
                  style={{ backgroundColor: item.dotColor }}
                  aria-hidden="true"
                />
              )}
              <span>{item.label}</span>
              <span className="tabular-nums text-[11px] opacity-85">
                {item.countText}
              </span>
            </button>
          )
        })}
      </nav>
    )
  }

  return (
    <aside
      aria-label="Lead Views and Pipeline Status"
      className="te-pane te-pane-rail w-[176px] xl:w-[212px] shrink-0 bg-[#FAFBFB] border-r border-[#E5E7EB] flex flex-col justify-between overflow-y-auto te-scroll-pane px-2.5 py-3 select-none"
    >
      <div className="space-y-4">
        {metricsError && !isMetricsLoading && (
          <div
            role="status"
            className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-2 text-[11.5px] text-[#B91C1C] flex items-center justify-between gap-2"
          >
            <span className="truncate" title={metricsError}>
              Counts unavailable
            </span>
            {onRetryMetrics && (
              <button
                type="button"
                onClick={onRetryMetrics}
                className="te-btn shrink-0 inline-flex items-center gap-1 font-semibold underline cursor-pointer"
              >
                <RefreshIcon className="h-3 w-3" />
                Retry
              </button>
            )}
          </div>
        )}

        <div className="space-y-0.5">
          <NavRow
            label="All Leads"
            icon="all"
            selected={isNavSelected(activeFilter, { type: 'all' })}
            countText={formatCount(metrics?.lead_totals.total_active, metricsAvailable)}
            onClick={() => onSelectFilter({ type: 'all' })}
          />
        </div>

        <div>
          <div className="px-2.5 mb-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B7280]">
            Pipeline Status
          </div>
          <nav className="space-y-0.5" aria-label="Pipeline Status Filters">
            {LEAD_STATUSES.map((status) => (
              <NavRow
                key={status}
                label={status}
                dotColor={STATUS_DOT_COLOR[status]}
                selected={isNavSelected(activeFilter, { type: 'status', status })}
                countText={formatCount(metrics?.lead_totals.by_status[status], metricsAvailable)}
                onClick={() => onSelectFilter({ type: 'status', status })}
              />
            ))}
          </nav>
        </div>

        <div>
          <div className="px-2.5 mb-1.5 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B7280]">
            Follow-Ups
          </div>
          <nav className="space-y-0.5" aria-label="Follow-up Filters">
            <NavRow
              label="Upcoming"
              icon="upcoming"
              selected={isNavSelected(activeFilter, { type: 'upcoming' })}
              countText={formatCount(metrics?.follow_up_metrics.upcoming, metricsAvailable)}
              onClick={() => onSelectFilter({ type: 'upcoming' })}
            />
            <NavRow
              label="Overdue"
              icon="overdue"
              selected={isNavSelected(activeFilter, { type: 'overdue' })}
              countText={formatCount(metrics?.follow_up_metrics.overdue, metricsAvailable)}
              urgentCount={metricsAvailable && overdueCount > 0}
              onClick={() => onSelectFilter({ type: 'overdue' })}
            />
          </nav>
        </div>
      </div>

      <div className="pt-3 mt-4 border-t border-[#E5E7EB]">
        <NavRow
          label="Archived Leads"
          icon="archived"
          selected={isNavSelected(activeFilter, { type: 'archived' })}
          countText={archivedTotal !== null ? String(archivedTotal) : '—'}
          onClick={() => onSelectFilter({ type: 'archived' })}
        />
      </div>
    </aside>
  )
}
