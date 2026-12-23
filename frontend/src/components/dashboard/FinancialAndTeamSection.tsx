import { useMemo, useState } from 'react'
import type {
  FinancialAnalyticsSection,
  TeamMemberPerformanceRow,
} from '../../types/dashboard'
import { formatCount, formatInr, formatRate } from '../../utils/currency'

type TeamSortField =
  | 'name'
  | 'total_owned_leads'
  | 'new_leads'
  | 'interested'
  | 'prospects'
  | 'enrolled'
  | 'enrolment_rate'
  | 'overdue_follow_ups'
  | 'upcoming_follow_ups'
  | 'unscheduled_follow_ups'
  | 'payments_received'
  | 'outstanding_payments'

export function FinancialAndTeamSection({
  financial,
  team,
  onInvestigateMember,
}: {
  financial: FinancialAnalyticsSection
  team: TeamMemberPerformanceRow[]
  onInvestigateMember: (userId: string) => void
}) {
  const [sortField, setSortField] = useState<TeamSortField>('total_owned_leads')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')

  const sortedTeam = useMemo(() => {
    const factor = sortDir === 'asc' ? 1 : -1
    return [...team].sort((a, b) => {
      if (sortField === 'name') {
        return factor * a.name.localeCompare(b.name)
      }
      const av = a[sortField] ?? -1
      const bv = b[sortField] ?? -1
      return factor * (av - bv)
    })
  }, [team, sortField, sortDir])

  function handleSort(field: TeamSortField) {
    if (sortField === field) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortField(field)
      setSortDir(field === 'name' ? 'asc' : 'desc')
    }
  }

  const paidPct =
    financial.total_recorded_fees > 0
      ? (financial.payments_received / financial.total_recorded_fees) * 100
      : 0
  const outstandingPct =
    financial.total_recorded_fees > 0 ? Math.max(0, 100 - paidPct) : 0

  const totalLeadsAccounted =
    financial.fully_paid_leads +
    financial.partially_paid_leads +
    financial.unrecorded_payment_leads

  return (
    <div className="space-y-4">
      {/* Section 4.3: Financial Analytics (Admin Only) */}
      <section
        aria-label="Financial analytics"
        className="te-dash-surface rounded-xl border p-4 space-y-4"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-[15px] font-semibold te-dash-text-primary">
                Financial Overview
              </h2>
              <span className="rounded bg-[#EFF6FF] border border-[#BFDBFE] px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide text-[#0A66FF]">
                Admin Only
              </span>
            </div>
            <p className="text-[11.5px] te-dash-text-muted mt-0.5">{financial.explanation}</p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {[
            {
              label: 'Total Recorded Fees',
              value: formatInr(financial.total_recorded_fees),
              hint: 'Sum of paid + remaining across matching leads with recorded payment info.',
              tone: 'default',
            },
            {
              label: 'Payments Received',
              value: formatInr(financial.payments_received),
              hint: 'Cumulative recorded amounts received across matching leads.',
              tone: 'positive',
            },
            {
              label: 'Outstanding Payments',
              value: formatInr(financial.outstanding_payments),
              hint: 'Cumulative remaining balance across partially paid leads.',
              tone: 'warning',
            },
            {
              label: 'Collection Rate',
              value: formatRate(financial.collection_rate),
              hint: 'Payments Received ÷ Total Recorded Fees × 100.',
              tone: 'accent',
            },
          ].map((kpi) => (
            <div
              key={kpi.label}
              className="te-dash-muted rounded-lg border p-3.5 space-y-1"
            >
              <div className="text-[12px] font-medium te-dash-text-secondary">{kpi.label}</div>
              <div
                className={`text-[21px] font-semibold tabular-nums tracking-[-0.02em] ${
                  kpi.tone === 'positive'
                    ? 'text-[#059669]'
                    : kpi.tone === 'warning'
                      ? 'text-[#D97706]'
                      : kpi.tone === 'accent'
                        ? 'te-dash-accent-text'
                        : 'te-dash-text-primary'
                }`}
              >
                {kpi.value}
              </div>
              <div className="text-[11px] te-dash-text-muted leading-snug">{kpi.hint}</div>
            </div>
          ))}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-1">
          <div className="rounded-lg border te-dash-border p-3 space-y-2">
            <div className="flex items-center justify-between text-[12px]">
              <span className="font-semibold te-dash-text-primary">Fee Collection Ratio</span>
              <span className="tabular-nums te-dash-text-secondary">
                {financial.total_recorded_fees > 0
                  ? `${paidPct.toFixed(1)}% Collected · ${outstandingPct.toFixed(1)}% Outstanding`
                  : 'No recorded fees'}
              </span>
            </div>
            <div
              role="img"
              aria-label="Collected vs outstanding fees ratio"
              className="h-3 w-full rounded-full overflow-hidden flex bg-black/[0.06]"
            >
              {financial.total_recorded_fees > 0 && (
                <>
                  <div
                    className="h-full bg-[#059669]"
                    style={{ width: `${paidPct}%` }}
                    title={`Payments Received: ${formatInr(financial.payments_received)}`}
                  />
                  <div
                    className="h-full bg-[#F59E0B]"
                    style={{ width: `${outstandingPct}%` }}
                    title={`Outstanding: ${formatInr(financial.outstanding_payments)}`}
                  />
                </>
              )}
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div className="rounded-lg border te-dash-border px-3 py-2">
              <div className="text-[11px] te-dash-text-muted">Fully Paid Leads</div>
              <div className="text-[18px] font-semibold tabular-nums text-[#059669]">
                {formatCount(financial.fully_paid_leads)}
              </div>
            </div>
            <div className="rounded-lg border te-dash-border px-3 py-2">
              <div className="text-[11px] te-dash-text-muted">Partially Paid</div>
              <div className="text-[18px] font-semibold tabular-nums text-[#D97706]">
                {formatCount(financial.partially_paid_leads)}
              </div>
            </div>
            <div className="rounded-lg border te-dash-border px-3 py-2">
              <div className="text-[11px] te-dash-text-muted">Not Recorded</div>
              <div className="text-[18px] font-semibold tabular-nums te-dash-text-secondary">
                {formatCount(financial.unrecorded_payment_leads)}
              </div>
              {totalLeadsAccounted > 0 && (
                <div className="text-[10px] te-dash-text-muted">Excluded from debt</div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Section 4.4: Team Performance Table (Admin Only) */}
      <section
        aria-label="Team performance"
        className="te-dash-surface rounded-xl border p-4 space-y-3"
      >
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-[15px] font-semibold te-dash-text-primary">
                Team Performance
              </h2>
              <span className="rounded bg-[#EFF6FF] border border-[#BFDBFE] px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide text-[#0A66FF]">
                Admin Only
              </span>
            </div>
            <p className="text-[11.5px] te-dash-text-muted mt-0.5">
              Attributed strictly by current lead ownership (shared Edit/View access never inflates owner totals). Click any team member to filter matching leads.
            </p>
          </div>
        </div>

        <div
          tabIndex={0}
          role="region"
          aria-label="Team performance metrics table"
          className="overflow-x-auto"
        >
          <table className="w-full min-w-[960px] text-left border-collapse text-[12px]">
            <thead>
              <tr className="border-b te-dash-border text-[10.5px] uppercase tracking-wider te-dash-text-muted">
                {(
                  [
                    ['name', 'Team Member', false],
                    ['total_owned_leads', 'Owned Leads', true],
                    ['new_leads', 'New', true],
                    ['interested', 'Interested', true],
                    ['prospects', 'Prospects', true],
                    ['enrolled', 'Enrolled', true],
                    ['enrolment_rate', 'Conv. Rate', true],
                    ['overdue_follow_ups', 'Overdue', true],
                    ['upcoming_follow_ups', 'Upcoming', true],
                    ['unscheduled_follow_ups', 'Unscheduled', true],
                    ['payments_received', 'Paid', true],
                    ['outstanding_payments', 'Outstanding', true],
                  ] as const
                ).map(([key, label, numeric]) => (
                  <th
                    key={key}
                    scope="col"
                    aria-sort={
                      sortField === key
                        ? sortDir === 'asc'
                          ? 'ascending'
                          : 'descending'
                        : undefined
                    }
                    className={`py-2 pr-3 font-semibold whitespace-nowrap ${
                      numeric ? 'text-right' : ''
                    }`}
                  >
                    <button
                      type="button"
                      aria-description="Sortable"
                      onClick={() => handleSort(key)}
                      className="inline-flex items-center gap-1 hover:opacity-80 cursor-pointer"
                    >
                      <span>{label}</span>
                      {sortField === key && <span>{sortDir === 'asc' ? '↑' : '↓'}</span>}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y te-dash-row-border">
              {sortedTeam.map((row) => (
                <tr key={row.user_id} className="hover:bg-black/[0.02]">
                  <td className="py-2 pr-3 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => onInvestigateMember(row.user_id)}
                      className="te-btn text-left hover:underline cursor-pointer"
                    >
                      <span className="font-semibold te-dash-text-primary">{row.name}</span>
                      {!row.is_active && (
                        <span className="ml-1.5 rounded bg-[#F3F4F6] px-1.5 py-0.5 text-[10px] text-[#6B7280]">
                          Inactive
                        </span>
                      )}
                    </button>
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums font-semibold te-dash-text-primary">
                    {formatCount(row.total_owned_leads)}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums te-dash-text-secondary">
                    {formatCount(row.new_leads)}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums te-dash-text-secondary">
                    {formatCount(row.interested)}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums te-dash-text-secondary">
                    {formatCount(row.prospects)}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums font-medium text-[#059669]">
                    {formatCount(row.enrolled)}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums te-dash-text-secondary">
                    {formatRate(row.enrolment_rate)}
                  </td>
                  <td
                    className={`py-2 pr-3 text-right tabular-nums font-medium ${
                      row.overdue_follow_ups > 0 ? 'text-[#DC2626]' : 'te-dash-text-muted'
                    }`}
                  >
                    {formatCount(row.overdue_follow_ups)}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums te-dash-text-secondary">
                    {formatCount(row.upcoming_follow_ups)}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums te-dash-text-muted">
                    {formatCount(row.unscheduled_follow_ups)}
                  </td>
                  <td className="py-2 pr-3 text-right tabular-nums font-medium text-[#059669] whitespace-nowrap">
                    {formatInr(row.payments_received)}
                  </td>
                  <td className="py-2 text-right tabular-nums text-[#D97706] whitespace-nowrap">
                    {formatInr(row.outstanding_payments)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
