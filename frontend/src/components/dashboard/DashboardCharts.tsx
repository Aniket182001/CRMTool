import { useId, useMemo, useState } from 'react'
import type {
  AnalyticsBreakdownItem,
  GeographicalBreakdownSection,
  GrowthTrendSection,
  LeadAgeingSection,
  TrendGranularity,
} from '../../types/dashboard'
import { formatCount, formatRate } from '../../utils/currency'

const STATUS_COLOR_MAP: Record<string, string> = {
  'New Leads': '#BE185D',
  'Call Back': '#D97706',
  Interested: '#0D9488',
  Prospects: '#7C3AED',
  Enrolled: '#059669',
  'Not Interested': '#64748B',
  'Wrong Number': '#DC2626',
}

const GRANULARITIES: ReadonlyArray<{ value: TrendGranularity; label: string }> = [
  { value: 'daily', label: 'Daily' },
  { value: 'weekly', label: 'Weekly' },
  { value: 'monthly', label: 'Monthly' },
  { value: 'yearly', label: 'Yearly' },
]

export function GrowthTrendChart({
  growthTrend,
  onChangeGranularity,
}: {
  growthTrend: GrowthTrendSection
  onChangeGranularity: (g: TrendGranularity) => void
}) {
  const gradId = useId()
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null)
  const series = growthTrend.series

  const maxY = useMemo(() => {
    let m = 1
    for (const pt of series) {
      if (pt.leads_created > m) m = pt.leads_created
      if (pt.recorded_enrolments !== null && pt.recorded_enrolments > m) {
        m = pt.recorded_enrolments
      }
    }
    return m
  }, [series])

  const W = 720
  const H = 220
  const padL = 36
  const padR = 16
  const padT = 16
  const padB = 34
  const plotW = W - padL - padR
  const plotH = H - padT - padB

  const points = useMemo(() => {
    if (series.length === 0) return []
    const stepX = series.length > 1 ? plotW / (series.length - 1) : 0
    return series.map((pt, idx) => {
      const x = series.length === 1 ? padL + plotW / 2 : padL + idx * stepX
      const yCreated = padT + plotH - (pt.leads_created / maxY) * plotH
      const yEnrolled =
        pt.recorded_enrolments !== null
          ? padT + plotH - (pt.recorded_enrolments / maxY) * plotH
          : null
      return { ...pt, x, yCreated, yEnrolled }
    })
  }, [series, plotW, plotH, maxY])

  const linePath = useMemo(() => {
    if (points.length === 0) return ''
    return points.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.yCreated.toFixed(1)}`).join(' ')
  }, [points])

  const areaPath = useMemo(() => {
    if (points.length === 0) return ''
    const base = padT + plotH
    const first = points[0]
    const last = points[points.length - 1]
    return `${linePath} L${last.x.toFixed(1)},${base} L${first.x.toFixed(1)},${base} Z`
  }, [linePath, points, plotH])

  const enrolledLinePath = useMemo(() => {
    if (!growthTrend.enrolment_series_available || points.length === 0) return ''
    return points
      .filter((p) => p.yEnrolled !== null)
      .map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${(p.yEnrolled as number).toFixed(1)}`)
      .join(' ')
  }, [points, growthTrend.enrolment_series_available])

  const activePoint = hoveredIdx !== null && points[hoveredIdx] ? points[hoveredIdx] : null
  const labelStride = Math.max(1, Math.ceil(points.length / 8))

  return (
    <section
      aria-label="Lead growth trend"
      className="te-dash-surface rounded-xl border p-4 flex flex-col justify-between gap-3"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[14.5px] font-semibold te-dash-text-primary">
            Lead Growth Trend
          </h2>
          <p className="text-[11.5px] te-dash-text-muted">
            Grouped by {growthTrend.date_basis}
            {growthTrend.enrolment_series_available
              ? ' with recorded Enrolment status transitions'
              : ''}
          </p>
        </div>

        <div
          role="group"
          aria-label="Trend time granularity"
          className="te-dash-muted inline-flex rounded-lg border p-0.5 gap-0.5"
        >
          {GRANULARITIES.map((g) => {
            const active = growthTrend.granularity === g.value
            return (
              <button
                key={g.value}
                type="button"
                aria-pressed={active}
                onClick={() => onChangeGranularity(g.value)}
                className={`te-btn rounded-md px-2.5 py-1 text-[11.5px] font-medium transition-colors cursor-pointer ${
                  active
                    ? 'te-dash-surface shadow-xs border te-dash-text-primary font-semibold'
                    : 'te-dash-text-secondary hover:opacity-85 border border-transparent'
                }`}
              >
                {g.label}
              </button>
            )
          })}
        </div>
      </div>

      {series.length === 0 ? (
        <div className="te-dash-muted rounded-lg border h-[200px] flex items-center justify-center text-[12.5px]">
          No lead creation points match the selected filters.
        </div>
      ) : (
        <div className="relative">
          {activePoint && (
            <div
              role="status"
              className="te-dash-surface absolute right-2 top-1 z-10 rounded-lg border px-3 py-1.5 shadow-sm text-[11.5px] pointer-events-none"
            >
              <div className="font-semibold te-dash-text-primary">{activePoint.label}</div>
              <div className="flex items-center gap-3 mt-0.5 tabular-nums">
                <span className="text-[#0A66FF] font-medium">
                  Created: {formatCount(activePoint.leads_created)}
                </span>
                {activePoint.recorded_enrolments !== null && (
                  <span className="text-[#059669] font-medium">
                    Enrolled: {formatCount(activePoint.recorded_enrolments)}
                  </span>
                )}
              </div>
            </div>
          )}

          <svg
            role="img"
            aria-label="Lead creation trend chart"
            viewBox={`0 0 ${W} ${H}`}
            className="w-full h-[210px] overflow-visible select-none"
            onMouseLeave={() => setHoveredIdx(null)}
          >
            <defs>
              <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" style={{ stopColor: 'var(--te-brand-primary)', stopOpacity: 0.22 }} />
                <stop offset="100%" style={{ stopColor: 'var(--te-brand-primary)', stopOpacity: 0.01 }} />
              </linearGradient>
            </defs>

            {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
              const y = padT + plotH - frac * plotH
              const tick = Math.round(frac * maxY)
              return (
                <g key={frac}>
                  <line
                    x1={padL}
                    x2={W - padR}
                    y1={y}
                    y2={y}
                    stroke="currentColor"
                    strokeOpacity="0.1"
                    strokeDasharray="3 3"
                  />
                  <text
                    x={padL - 8}
                    y={y + 3.5}
                    textAnchor="end"
                    fontSize="10"
                    fill="currentColor"
                    fillOpacity="0.58"
                  >
                    {tick}
                  </text>
                </g>
              )
            })}

            {points.length > 1 && <path d={areaPath} fill={`url(#${gradId})`} />}
            {points.length > 1 && (
              <path
                d={linePath}
                fill="none"
                style={{ stroke: 'var(--te-brand-primary)' }}
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            )}
            {enrolledLinePath && points.length > 1 && (
              <path
                d={enrolledLinePath}
                fill="none"
                stroke="#059669"
                strokeWidth="2"
                strokeDasharray="5 3"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            )}

            {points.map((pt, idx) => {
              const isLast = idx === points.length - 1
              const tooCloseToLast = !isLast && points.length - 1 - idx < Math.max(2, labelStride)
              const showLabel = isLast || (idx % labelStride === 0 && !tooCloseToLast)
              const isActive = hoveredIdx === idx
              return (
                <g key={pt.bucket_key}>
                  <circle
                    cx={pt.x}
                    cy={pt.yCreated}
                    r={isActive ? 5 : points.length <= 15 ? 3.2 : 2}
                    style={{ fill: 'var(--te-brand-primary)' }}
                    stroke="#ffffff"
                    strokeWidth="1.4"
                  />
                  {pt.yEnrolled !== null && (
                    <circle
                      cx={pt.x}
                      cy={pt.yEnrolled}
                      r={isActive ? 4.5 : 2.5}
                      fill="#059669"
                      stroke="#ffffff"
                      strokeWidth="1.2"
                    />
                  )}
                  <rect
                    x={pt.x - Math.max(8, plotW / Math.max(series.length, 1) / 2)}
                    y={padT}
                    width={Math.max(16, plotW / Math.max(series.length, 1))}
                    height={plotH}
                    fill="transparent"
                    tabIndex={0}
                    aria-label={`${pt.label}: ${pt.leads_created} leads created${
                      pt.recorded_enrolments !== null
                        ? `, ${pt.recorded_enrolments} recorded enrolments`
                        : ''
                    }`}
                    onMouseEnter={() => setHoveredIdx(idx)}
                    onFocus={() => setHoveredIdx(idx)}
                    className="focus:outline-none cursor-crosshair"
                  />
                  {showLabel && (
                    <text
                      x={pt.x}
                      y={H - 10}
                      textAnchor="middle"
                      fontSize="10"
                      fill="currentColor"
                      fillOpacity="0.62"
                    >
                      {pt.label}
                    </text>
                  )}
                </g>
              )
            })}
          </svg>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] te-dash-text-muted">
            <div className="flex items-center gap-3">
              <span className="inline-flex items-center gap-1.5">
                <span
                  className="h-2.5 w-2.5 rounded-full"
                  style={{ backgroundColor: 'var(--te-brand-primary)' }}
                />
                Leads Created
              </span>
              {growthTrend.enrolment_series_available && (
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-[#059669]" />
                  Recorded Enrolments
                </span>
              )}
            </div>
            <span>{growthTrend.enrolment_series_note}</span>
          </div>
        </div>
      )}
    </section>
  )
}

export function StatusDonutChart({
  items,
  totalLeads,
  onSelectStatus,
}: {
  items: AnalyticsBreakdownItem[]
  totalLeads: number
  onSelectStatus: (status: string) => void
}) {
  const [hoveredKey, setHoveredKey] = useState<string | null>(null)
  const size = 176
  const radius = 64
  const circumference = 2 * Math.PI * radius

  const segments = useMemo(() => {
    if (totalLeads <= 0) return []
    let cumulative = 0
    return items
      .filter((item) => item.total_leads > 0)
      .map((item) => {
        const fraction = item.total_leads / totalLeads
        const length = fraction * circumference
        const offset = -cumulative * circumference
        cumulative += fraction
        return {
          ...item,
          color: STATUS_COLOR_MAP[item.label] ?? '#64748B',
          length,
          offset,
        }
      })
  }, [items, totalLeads, circumference])

  const hovered = items.find((i) => i.key === hoveredKey) ?? null

  return (
    <section
      aria-label="Lead status distribution"
      className="te-dash-surface rounded-xl border p-4 flex flex-col justify-between gap-3"
    >
      <div>
        <h2 className="text-[14.5px] font-semibold te-dash-text-primary">
          Lead Status Distribution
        </h2>
        <p className="text-[11.5px] te-dash-text-muted">
          Current pipeline snapshot (click any status to view matching leads)
        </p>
      </div>

      <div className="flex flex-col sm:flex-row items-center gap-4">
        <div className="relative shrink-0" style={{ width: size, height: size }}>
          <svg
            role="img"
            aria-label="Lead status donut chart"
            viewBox={`0 0 ${size} ${size}`}
            className="w-full h-full -rotate-90"
            onMouseLeave={() => setHoveredKey(null)}
          >
            <circle
              cx={size / 2}
              cy={size / 2}
              r={radius}
              fill="none"
              stroke="currentColor"
              strokeOpacity="0.1"
              strokeWidth="22"
            />
            {segments.map((seg) => (
              <circle
                key={seg.key}
                cx={size / 2}
                cy={size / 2}
                r={radius}
                fill="none"
                stroke={seg.color}
                strokeWidth={hoveredKey === seg.key ? 26 : 22}
                strokeDasharray={`${seg.length} ${circumference}`}
                strokeDashoffset={seg.offset}
                onMouseEnter={() => setHoveredKey(seg.key)}
                onClick={() => onSelectStatus(seg.key)}
                className="transition-all duration-150 cursor-pointer"
              />
            ))}
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center text-center pointer-events-none px-3">
            <span className="text-[20px] font-semibold tabular-nums te-dash-text-primary leading-tight">
              {hovered ? formatCount(hovered.total_leads) : formatCount(totalLeads)}
            </span>
            <span className="text-[10.5px] te-dash-text-muted truncate max-w-[100px]">
              {hovered ? hovered.label : 'Matching Leads'}
            </span>
            {hovered && (
              <span className="text-[10px] font-medium te-dash-accent-text tabular-nums">
                {formatRate(hovered.pct_of_leads)}
              </span>
            )}
          </div>
        </div>

        <div className="w-full flex-1 space-y-1">
          {items.map((item) => {
            const color = STATUS_COLOR_MAP[item.label] ?? '#64748B'
            return (
              <button
                key={item.key}
                type="button"
                onMouseEnter={() => setHoveredKey(item.key)}
                onFocus={() => setHoveredKey(item.key)}
                onMouseLeave={() => setHoveredKey(null)}
                onClick={() => onSelectStatus(item.key)}
                className="te-btn te-dash-hover w-full rounded-md px-2 py-1 text-[12px] flex items-center justify-between gap-2 transition-colors cursor-pointer"
              >
                <span className="inline-flex items-center gap-2 min-w-0">
                  <span
                    className="h-2.5 w-2.5 rounded-full shrink-0"
                    style={{ backgroundColor: color }}
                  />
                  <span className="truncate te-dash-text-ui font-medium">{item.label}</span>
                </span>
                <span className="shrink-0 tabular-nums text-[11.5px] te-dash-text-secondary">
                  <strong className="te-dash-text-primary font-semibold">
                    {formatCount(item.total_leads)}
                  </strong>{' '}
                  ({item.pct_of_leads !== null ? `${item.pct_of_leads.toFixed(1)}%` : '0.0%'})
                </span>
              </button>
            )
          })}
        </div>
      </div>

      <p className="text-[11px] te-dash-text-muted">
        Reflects current lead statuses, not a historical stage-conversion funnel.
      </p>
    </section>
  )
}

type SortKey = 'label' | 'total_leads' | 'enrolled_leads' | 'enrolment_rate'

export function SourceAnalyticsCard({
  items,
  onSelectSource,
}: {
  items: AnalyticsBreakdownItem[]
  onSelectSource?: (sourceKey: string) => void
}) {
  const [sortBy, setSortBy] = useState<SortKey>('total_leads')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')
  const [showAll, setShowAll] = useState(false)

  const sorted = useMemo(() => {
    const factor = sortDir === 'asc' ? 1 : -1
    return [...items].sort((a, b) => {
      if (sortBy === 'label') return factor * a.label.localeCompare(b.label)
      const av = a[sortBy] ?? -1
      const bv = b[sortBy] ?? -1
      return factor * (av - bv)
    })
  }, [items, sortBy, sortDir])

  const visible = showAll ? sorted : sorted.slice(0, 8)
  const maxCount = Math.max(1, ...items.map((i) => i.total_leads))

  function toggleSort(key: SortKey) {
    if (sortBy === key) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortBy(key)
      setSortDir(key === 'label' ? 'asc' : 'desc')
    }
  }

  return (
    <section
      aria-label="Lead source analytics"
      className="te-dash-surface rounded-xl border p-4 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-[14.5px] font-semibold te-dash-text-primary">
            Lead Source Analytics
          </h2>
          <p className="text-[11.5px] te-dash-text-muted">
            Lead volume, enrolments, and conversion share by acquisition source
          </p>
        </div>
        {sorted.length > 8 && (
          <button
            type="button"
            onClick={() => setShowAll((prev) => !prev)}
            className="te-btn te-dash-input rounded-md border px-2.5 py-1 text-[11.5px] font-medium cursor-pointer"
          >
            {showAll ? 'Show Top 8' : `View All (${sorted.length})`}
          </button>
        )}
      </div>

      {sorted.length === 0 ? (
        <div className="te-dash-muted rounded-lg border p-6 text-center text-[12.5px]">
          No lead source records match the active filters.
        </div>
      ) : (
        <div
          tabIndex={0}
          role="region"
          aria-label="Lead source performance table"
          className="overflow-x-auto"
        >
          <table className="w-full text-left border-collapse text-[12px]">
            <thead>
              <tr className="border-b te-dash-border text-[11px] uppercase tracking-wider te-dash-text-muted">
                {(
                  [
                    ['label', 'Source'],
                    ['total_leads', 'Leads'],
                    ['enrolled_leads', 'Enrolled'],
                    ['enrolment_rate', 'Conv. Rate'],
                  ] as const
                ).map(([key, title]) => (
                  <th
                    key={key}
                    scope="col"
                    aria-sort={
                      sortBy === key
                        ? sortDir === 'asc'
                          ? 'ascending'
                          : 'descending'
                        : undefined
                    }
                    className={`py-2 pr-3 font-semibold ${key !== 'label' ? 'text-right' : ''}`}
                  >
                    <button
                      type="button"
                      aria-description="Sortable"
                      onClick={() => toggleSort(key)}
                      className="inline-flex items-center gap-1 hover:opacity-80 cursor-pointer"
                    >
                      <span>{title}</span>
                      {sortBy === key && <span>{sortDir === 'asc' ? '↑' : '↓'}</span>}
                    </button>
                  </th>
                ))}
                <th scope="col" className="py-2 text-right font-semibold">
                  Share
                </th>
              </tr>
            </thead>
            <tbody className="divide-y te-dash-row-border">
              {visible.map((row) => {
                const barWidth = Math.max(4, Math.round((row.total_leads / maxCount) * 100))
                return (
                  <tr key={row.key} className="te-dash-hover">
                    <td className="py-2 pr-3 min-w-[180px]">
                      <div className="space-y-1">
                        {onSelectSource ? (
                          <button
                            type="button"
                            onClick={() => onSelectSource(row.key)}
                            className="te-btn font-medium te-dash-text-primary hover:underline text-left cursor-pointer"
                          >
                            {row.label}
                          </button>
                        ) : (
                          <span className="font-medium te-dash-text-primary">{row.label}</span>
                        )}
                        <div className="te-dash-track h-1.5 w-full rounded-full overflow-hidden">
                          <div
                            className="h-full rounded-full"
                            style={{ width: `${barWidth}%`, backgroundColor: 'var(--te-brand-primary)' }}
                          />
                        </div>
                      </div>
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums font-semibold te-dash-text-primary">
                      {formatCount(row.total_leads)}
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums font-medium text-[#059669]">
                      {formatCount(row.enrolled_leads)}
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums te-dash-text-secondary">
                      {formatRate(row.enrolment_rate)}
                    </td>
                    <td className="py-2 text-right tabular-nums te-dash-text-muted">
                      {row.pct_of_leads !== null ? `${row.pct_of_leads.toFixed(1)}%` : '—'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

export function LeadAgeingCard({ ageing }: { ageing: LeadAgeingSection }) {
  const maxBucket = Math.max(1, ...ageing.buckets.map((b) => b.count))

  return (
    <section
      aria-label="Lead ageing"
      className="te-dash-surface rounded-xl border p-4 flex flex-col justify-between gap-3"
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 className="text-[14.5px] font-semibold te-dash-text-primary">Lead Ageing</h2>
          <p className="text-[11.5px] te-dash-text-muted">
            Open leads by time since creation ({formatCount(ageing.open_leads_count)} open,{' '}
            {formatCount(ageing.closed_excluded_count)} closed excluded)
          </p>
        </div>
      </div>

      <div className="space-y-2.5">
        {ageing.buckets.map((bucket) => {
          const widthPct =
            ageing.open_leads_count > 0
              ? Math.max(bucket.count > 0 ? 5 : 0, Math.round((bucket.count / maxBucket) * 100))
              : 0
          return (
            <div key={bucket.key} className="space-y-1">
              <div className="flex items-center justify-between text-[12px]">
                <span className="font-medium te-dash-text-ui">{bucket.label}</span>
                <span className="tabular-nums te-dash-text-secondary">
                  <strong className="te-dash-text-primary font-semibold">
                    {formatCount(bucket.count)}
                  </strong>{' '}
                  {bucket.pct_of_open_leads !== null
                    ? `(${bucket.pct_of_open_leads.toFixed(1)}%)`
                    : ''}
                </span>
              </div>
              <div className="te-dash-track h-2 w-full rounded-full overflow-hidden">
                <div
                  className="h-full rounded-full bg-[#7C3AED]"
                  style={{ width: `${widthPct}%` }}
                />
              </div>
            </div>
          )
        })}
      </div>

      <p className="text-[11px] te-dash-text-muted leading-snug">{ageing.note}</p>
    </section>
  )
}

export function GeographicalAnalyticsCard({
  geo,
  onSelectLocationFilter,
}: {
  geo: GeographicalBreakdownSection
  onSelectLocationFilter?: (kind: 'city' | 'state', key: string) => void
}) {
  const [tab, setTab] = useState<'cities' | 'states' | 'countries'>('cities')
  const items =
    tab === 'cities' ? geo.top_cities : tab === 'states' ? geo.top_states : geo.countries
  const top = items.slice(0, 8)
  const maxVal = Math.max(1, ...top.map((i) => i.total_leads))

  return (
    <section
      aria-label="Geographical analytics"
      className="te-dash-surface rounded-xl border p-4 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-[14.5px] font-semibold te-dash-text-primary">
            Geographical Distribution
          </h2>
          <p className="text-[11.5px] te-dash-text-muted">
            Top lead hubs by recorded location
          </p>
        </div>

        <div className="te-dash-muted inline-flex rounded-lg border p-0.5 gap-0.5">
          {(
            [
              ['cities', 'Cities'],
              ['states', 'States'],
              ['countries', 'Countries'],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              aria-pressed={tab === id}
              onClick={() => setTab(id)}
              className={`te-btn rounded-md px-2.5 py-1 text-[11.5px] font-medium cursor-pointer ${
                tab === id
                  ? 'te-dash-surface shadow-xs border te-dash-text-primary font-semibold'
                  : 'te-dash-text-secondary border border-transparent'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {top.length === 0 ? (
        <div className="te-dash-muted rounded-lg border p-6 text-center text-[12.5px]">
          No location data available for matching leads.
        </div>
      ) : (
        <div className="space-y-2">
          {top.map((row) => {
            const width = Math.max(4, Math.round((row.total_leads / maxVal) * 100))
            const canClick =
              onSelectLocationFilter &&
              row.key !== '__UNSPECIFIED__' &&
              (tab === 'cities' || tab === 'states')
            return (
              <div key={row.key} className="space-y-1 text-[12px]">
                <div className="flex items-center justify-between gap-2">
                  {canClick ? (
                    <button
                      type="button"
                      onClick={() =>
                        onSelectLocationFilter(tab === 'cities' ? 'city' : 'state', row.key)
                      }
                      className="te-btn font-medium te-dash-text-primary hover:underline truncate cursor-pointer"
                    >
                      {row.label}
                    </button>
                  ) : (
                    <span className="font-medium te-dash-text-primary truncate">{row.label}</span>
                  )}
                  <span className="shrink-0 tabular-nums te-dash-text-secondary">
                    <strong className="te-dash-text-primary font-semibold">
                      {formatCount(row.total_leads)}
                    </strong>{' '}
                    ({row.pct_of_leads !== null ? `${row.pct_of_leads.toFixed(1)}%` : '0.0%'}) ·{' '}
                    <span className="text-[#059669]">{row.enrolled_leads} enrolled</span>
                  </span>
                </div>
                <div className="te-dash-track h-1.5 w-full rounded-full overflow-hidden">
                  <div
                    className="h-full rounded-full bg-[#0D9488]"
                    style={{ width: `${width}%` }}
                  />
                </div>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}
