import { useState } from 'react'
import type { CourseAndServiceAnalytics } from '../../types/dashboard'
import { formatCount, formatRate } from '../../utils/currency'

type CourseTab = 'enquired' | 'enrolled' | 'corporate'

export function CourseServiceSection({
  data,
  onSelectCourse,
  onSelectServiceType,
}: {
  data: CourseAndServiceAnalytics
  onSelectCourse?: (courseName: string) => void
  onSelectServiceType?: (serviceType: string) => void
}) {
  const [activeTab, setActiveTab] = useState<CourseTab>('enquired')
  const [limitMode, setLimitMode] = useState<5 | 10 | 'all'>(5)

  const list =
    activeTab === 'enquired'
      ? data.most_enquired_courses
      : activeTab === 'enrolled'
        ? data.most_enrolled_courses
        : data.corporate_services

  const displayed = limitMode === 'all' ? list : list.slice(0, limitMode)
  const maxVal = Math.max(
    1,
    ...displayed.map((i) => (activeTab === 'enrolled' ? i.enrolled_leads : i.total_leads)),
  )

  return (
    <section
      aria-label="Course and service analytics"
      className="te-dash-surface rounded-xl border p-4 space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-[14.5px] font-semibold te-dash-text-primary">
            Course &amp; Service Analytics
          </h2>
          <p className="text-[11.5px] te-dash-text-muted">{data.disclosure}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="te-dash-muted inline-flex rounded-lg border p-0.5 gap-0.5">
            {(
              [
                ['enquired', 'Most Enquired'],
                ['enrolled', 'Most Enrolled'],
                ['corporate', 'Corporate Services'],
              ] as const
            ).map(([id, lbl]) => (
              <button
                key={id}
                type="button"
                aria-pressed={activeTab === id}
                onClick={() => setActiveTab(id)}
                className={`te-btn rounded-md px-2.5 py-1 text-[11.5px] font-medium cursor-pointer ${
                  activeTab === id
                    ? 'te-dash-surface shadow-xs border te-dash-text-primary font-semibold'
                    : 'te-dash-text-secondary border border-transparent'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>

          <div className="te-dash-muted inline-flex rounded-lg border p-0.5 gap-0.5">
            {([5, 10, 'all'] as const).map((lim) => (
              <button
                key={String(lim)}
                type="button"
                aria-pressed={limitMode === lim}
                onClick={() => setLimitMode(lim)}
                className={`te-btn rounded-md px-2 py-1 text-[11px] font-medium cursor-pointer ${
                  limitMode === lim
                    ? 'te-dash-surface shadow-xs border te-dash-text-primary font-semibold'
                    : 'te-dash-text-secondary border border-transparent'
                }`}
              >
                {lim === 'all' ? 'All' : `Top ${lim}`}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Service Type Summary Strip */}
        <div className="te-dash-muted rounded-lg border p-3.5 space-y-2.5">
          <div className="text-[12px] font-semibold uppercase tracking-wider te-dash-text-secondary">
            Service Type Mix
          </div>
          {data.service_types.length === 0 ? (
            <p className="text-[12px] te-dash-text-muted">No service types recorded.</p>
          ) : (
            <div className="space-y-2">
              {data.service_types.map((st) => (
                <div
                  key={st.key}
                  className="te-dash-surface rounded-md border px-3 py-2 flex items-center justify-between gap-2 text-[12px]"
                >
                  {onSelectServiceType ? (
                    <button
                      type="button"
                      onClick={() => onSelectServiceType(st.key)}
                      className="te-btn font-medium te-dash-text-primary hover:underline text-left truncate cursor-pointer"
                    >
                      {st.label}
                    </button>
                  ) : (
                    <span className="font-medium te-dash-text-primary truncate">{st.label}</span>
                  )}
                  <span className="shrink-0 tabular-nums text-[11.5px] te-dash-text-secondary">
                    <strong className="te-dash-text-primary">{formatCount(st.total_leads)}</strong> (
                    {st.pct_of_leads !== null ? `${st.pct_of_leads.toFixed(1)}%` : '0.0%'}) ·{' '}
                    <span className="text-[#059669]">{st.enrolled_leads} enr.</span>
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Courses / Corporate Breakdown */}
        <div className="lg:col-span-2">
          {displayed.length === 0 ? (
            <div className="te-dash-muted rounded-lg border h-full min-h-[150px] flex items-center justify-center text-[12.5px]">
              No matching {activeTab === 'corporate' ? 'corporate services' : 'courses'} recorded.
            </div>
          ) : (
            <div className="space-y-2">
              {displayed.map((item) => {
                const metricVal =
                  activeTab === 'enrolled' ? item.enrolled_leads : item.total_leads
                const widthPct = Math.max(
                  metricVal > 0 ? 5 : 0,
                  Math.round((metricVal / maxVal) * 100),
                )
                return (
                  <div
                    key={item.key}
                    className="rounded-lg border te-dash-border px-3 py-2 space-y-1.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
                      {onSelectCourse && activeTab !== 'corporate' ? (
                        <button
                          type="button"
                          onClick={() => onSelectCourse(item.key)}
                          className="te-btn font-medium te-dash-text-primary hover:underline text-left cursor-pointer"
                        >
                          {item.label}
                        </button>
                      ) : (
                        <span className="font-medium te-dash-text-primary">{item.label}</span>
                      )}
                      <div className="flex items-center gap-3 tabular-nums text-[11.5px] te-dash-text-secondary">
                        <span>
                          Leads:{' '}
                          <strong className="te-dash-text-primary">
                            {formatCount(item.total_leads)}
                          </strong>
                        </span>
                        <span className="text-[#059669]">
                          Enrolled: <strong>{formatCount(item.enrolled_leads)}</strong>
                        </span>
                        <span>Conv: {formatRate(item.enrolment_rate)}</span>
                      </div>
                    </div>
                    <div className="te-dash-track h-1.5 w-full rounded-full overflow-hidden">
                      <div
                        className="h-full rounded-full"
                        style={{
                          width: `${widthPct}%`,
                          backgroundColor:
                            activeTab === 'enrolled' ? '#059669' : 'var(--te-brand-primary)',
                        }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
