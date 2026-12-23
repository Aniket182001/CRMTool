import type { DataQualitySection, FollowUpAnalyticsSection } from '../../types/dashboard'
import { formatCount } from '../../utils/currency'
import { formatDisplayDateTime } from '../../utils/datetime'
import { StatusBadge } from '../common/StatusBadge'
import type { LeadStatus } from '../../types/lead'

const BUCKET_COLORS: Record<string, string> = {
  overdue: '#DC2626',
  remaining_today: '#D97706',
  future_upcoming: '#0A66FF',
  unscheduled: '#94A3B8',
}

export function FollowUpAndQualitySection({
  followUp,
  quality,
  totalLeads,
  onOpenLead,
}: {
  followUp: FollowUpAnalyticsSection
  quality: DataQualitySection
  totalLeads: number
  onOpenLead: (leadId: string) => void
}) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      {/* Follow-Up Analytics & Immediate Attention Leads */}
      <section
        aria-label="Follow-up analytics"
        className="lg:col-span-7 te-dash-surface rounded-xl border p-4 space-y-4"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 className="text-[14.5px] font-semibold te-dash-text-primary">
              Follow-Up Analytics &amp; Immediate Attention
            </h2>
            <p className="text-[11.5px] te-dash-text-muted">
              Mutually exclusive schedule distribution alongside overlapping daily &amp; 7-day queues
            </p>
          </div>
          {followUp.due_today_overdue_overlap > 0 && (
            <span className="te-dash-chip rounded-md border px-2 py-0.5 text-[11px] font-medium">
              {followUp.due_today_overdue_overlap} lead(s) scheduled earlier today count in both Overdue and Due Today
            </span>
          )}
        </div>

        {/* Mutually Exclusive Stacked Bar */}
        <div className="space-y-2">
          <div
            role="img"
            aria-label="Mutually exclusive follow-up distribution"
            className="h-3.5 w-full rounded-full overflow-hidden flex bg-black/[0.06]"
          >
            {totalLeads > 0 &&
              followUp.mutually_exclusive_buckets.map((b) => {
                if (b.count === 0) return null
                const pct = (b.count / totalLeads) * 100
                return (
                  <div
                    key={b.key}
                    title={`${b.label}: ${b.count} (${pct.toFixed(1)}%)`}
                    style={{
                      width: `${pct}%`,
                      backgroundColor: BUCKET_COLORS[b.key] ?? '#94A3B8',
                    }}
                  />
                )
              })}
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11.5px]">
            {followUp.mutually_exclusive_buckets.map((b) => (
              <div
                key={b.key}
                className="te-dash-muted rounded-md border px-2.5 py-1.5 flex items-center justify-between gap-1.5"
              >
                <span className="inline-flex items-center gap-1.5 truncate">
                  <span
                    className="h-2.5 w-2.5 rounded-full shrink-0"
                    style={{ backgroundColor: BUCKET_COLORS[b.key] ?? '#94A3B8' }}
                  />
                  <span className="truncate te-dash-text-ui font-medium">{b.label}</span>
                </span>
                <span className="tabular-nums font-semibold te-dash-text-primary">
                  {formatCount(b.count)}
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* Compact Summary Strip */}
        <div className="flex flex-wrap items-center gap-3 text-[12px] te-dash-text-secondary border-t te-dash-border pt-2.5">
          <span>
            Due Today: <strong className="te-dash-text-primary">{formatCount(followUp.due_today_count)}</strong>
          </span>
          <span>•</span>
          <span>
            Due Next 7 Days:{' '}
            <strong className="te-dash-text-primary">{formatCount(followUp.due_next_7_days_count)}</strong>
          </span>
          <span>•</span>
          <span>
            Upcoming Total: <strong className="te-dash-text-primary">{formatCount(followUp.upcoming_count)}</strong>
          </span>
        </div>

        {/* Compact Clickable Attention Queue */}
        <div className="space-y-2">
          <div className="text-[12px] font-semibold te-dash-text-secondary">
            Leads Requiring Immediate Attention ({followUp.attention_leads.length})
          </div>
          {followUp.attention_leads.length === 0 ? (
            <div className="te-dash-muted rounded-lg border p-4 text-[12px] text-center">
              No overdue or due-today follow-ups in the current selection.
            </div>
          ) : (
            <div className="divide-y te-dash-row-border rounded-lg border te-dash-border overflow-hidden">
              {followUp.attention_leads.slice(0, 8).map((lead) => (
                <button
                  key={lead.id}
                  type="button"
                  onClick={() => onOpenLead(lead.id)}
                  className="te-btn w-full px-3 py-2 text-left flex flex-wrap items-center justify-between gap-2 hover:bg-black/[0.03] transition-colors cursor-pointer"
                >
                  <div className="min-w-0 flex items-center gap-2">
                    <span className="font-mono text-[11px] font-semibold te-dash-accent-text shrink-0">
                      {lead.lead_code}
                    </span>
                    <span className="text-[12.5px] font-medium te-dash-text-primary truncate">
                      {lead.full_name}
                    </span>
                    <StatusBadge status={lead.status as LeadStatus} compact />
                  </div>
                  <div className="flex items-center gap-2 text-[11.5px] shrink-0">
                    <span className="te-dash-text-muted">{lead.owner_name}</span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10.5px] font-semibold tabular-nums ${
                        lead.bucket === 'overdue'
                          ? 'bg-[#FEF2F2] text-[#B91C1C]'
                          : 'bg-[#FFFBEB] text-[#B45309]'
                      }`}
                    >
                      {lead.bucket === 'overdue' ? 'Overdue' : 'Today'} ·{' '}
                      {formatDisplayDateTime(lead.next_follow_up)}
                    </span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Data Quality & Activity Insights */}
      <section
        aria-label="Data quality and activity insights"
        className="lg:col-span-5 te-dash-surface rounded-xl border p-4 flex flex-col justify-between gap-3"
      >
        <div className="space-y-3">
          <div>
            <h2 className="text-[14.5px] font-semibold te-dash-text-primary">
              Data Quality &amp; Activity Insights
            </h2>
            <p className="text-[11.5px] te-dash-text-muted">
              Operational hygiene indicators and aggregate engagement counts (no private comment text exposed)
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {[
              {
                label: 'Missing Lead Source',
                value: formatCount(quality.missing_source_count),
                hint: 'Matching leads without a recorded source.',
              },
              {
                label: 'Unscheduled Follow-Ups',
                value: formatCount(quality.unscheduled_followup_count),
                hint: 'Leads without a next follow-up timestamp.',
              },
              {
                label: 'Missing Course / Service',
                value: formatCount(quality.missing_service_or_course_count),
                hint: 'Leads with no course, service name, or assigned service log.',
              },
              {
                label: 'Open Leads Stale >14d',
                value:
                  quality.open_stale_14d_count !== null
                    ? formatCount(quality.open_stale_14d_count)
                    : 'Unavailable',
                hint: 'Open leads with no logged comment or activity in 14+ days.',
              },
              {
                label: 'Comments Logged (Period)',
                value: formatCount(quality.comments_count_in_period),
                hint: 'Aggregate comment count logged during selected range.',
              },
              {
                label: 'Status Changes (Period)',
                value: formatCount(quality.status_changes_count_in_period),
                hint: 'Recorded workflow status transitions during selected range.',
              },
            ].map((item) => (
              <div
                key={item.label}
                className="te-dash-muted rounded-lg border p-3 flex flex-col justify-between gap-1"
              >
                <span className="text-[11.5px] font-medium te-dash-text-secondary">
                  {item.label}
                </span>
                <span className="text-[19px] font-semibold tabular-nums te-dash-text-primary">
                  {item.value}
                </span>
                <span className="text-[11px] te-dash-text-muted leading-snug">{item.hint}</span>
              </div>
            ))}
          </div>
        </div>

        <p className="text-[11px] te-dash-text-muted leading-snug">
          {quality.activity_date_basis_note}
        </p>
      </section>
    </div>
  )
}
