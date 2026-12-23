import { useState } from 'react'
import {
  DATE_PRESET_OPTIONS,
  DEFAULT_DASHBOARD_FILTER_STATE,
  type DashboardFilterOptions,
  type DashboardFilterState,
  type DateRangePreset,
  type FollowUpFilterOption,
} from '../../types/dashboard'
import { CloseIcon } from '../common/Icons'

const FOLLOW_UP_OPTIONS: ReadonlyArray<{ value: FollowUpFilterOption; label: string }> = [
  { value: 'overdue', label: 'Overdue' },
  { value: 'due_today', label: 'Due Today' },
  { value: 'due_next_7_days', label: 'Due Next 7 Days' },
  { value: 'upcoming', label: 'Upcoming' },
  { value: 'unscheduled', label: 'Unscheduled' },
]

function MultiCheckGroup({
  title,
  options,
  selected,
  onToggle,
}: {
  title: string
  options: ReadonlyArray<{ value: string; label: string; count?: number }>
  selected: string[]
  onToggle: (val: string) => void
}) {
  return (
    <fieldset className="te-dash-surface rounded-lg border p-2.5 space-y-1.5 min-w-0">
      <legend className="px-1 text-[11px] font-semibold uppercase tracking-wider te-dash-text-secondary">
        {title}
        {selected.length > 0 ? ` (${selected.length})` : ''}
      </legend>
      {options.length === 0 ? (
        <p className="text-[11px] te-dash-text-muted px-1 py-1">No recorded values</p>
      ) : (
        <div className="max-h-32 overflow-y-auto space-y-1 pr-1">
          {options.map((opt) => {
            const checked = selected.includes(opt.value)
            return (
              <label
                key={opt.value}
                className="flex items-center justify-between gap-2 rounded px-1.5 py-0.5 text-[11.5px] hover:bg-black/[0.03] cursor-pointer select-none"
              >
                <span className="inline-flex items-center gap-1.5 min-w-0">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => onToggle(opt.value)}
                    className="h-3.5 w-3.5 rounded border-[#D1D5DB] text-[#0A66FF]"
                  />
                  <span className="truncate te-dash-text-ui">{opt.label}</span>
                </span>
                {typeof opt.count === 'number' && (
                  <span className="shrink-0 tabular-nums text-[10.5px] te-dash-text-muted">
                    {opt.count}
                  </span>
                )}
              </label>
            )
          })}
        </div>
      )}
    </fieldset>
  )
}

function toggleArrayItem<T extends string>(arr: T[], value: T): T[] {
  return arr.includes(value) ? arr.filter((item) => item !== value) : [...arr, value]
}

export function DashboardFilterPanel({
  isAdmin,
  options,
  appliedFilters,
  onApply,
  onReset,
}: {
  isAdmin: boolean
  options: DashboardFilterOptions | undefined
  appliedFilters: DashboardFilterState
  onApply: (next: DashboardFilterState) => void
  onReset: () => void
}) {
  const [draft, setDraft] = useState<DashboardFilterState>(appliedFilters)

  const ownerOptions = (options?.owners ?? []).map((o) => ({
    value: o.user_id,
    label: o.is_active ? o.name : `${o.name} (Inactive)`,
    count: o.owned_count,
  }))

  return (
    <div
      aria-label="Advanced dashboard filters"
      className="te-dash-muted rounded-xl border p-3.5 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-3 text-[12px]">
          <label className="inline-flex items-center gap-1.5 font-medium te-dash-text-primary">
            <span>Lead Creation Date:</span>
            <select
              value={draft.datePreset}
              onChange={(e) =>
                setDraft((prev) => ({
                  ...prev,
                  datePreset: e.target.value as DateRangePreset,
                }))
              }
              className="te-dash-input h-8 rounded-md border px-2 text-[12px]"
            >
              {DATE_PRESET_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>

          {draft.datePreset === 'custom' && (
            <div className="flex flex-wrap items-center gap-2">
              <label className="inline-flex items-center gap-1">
                <span className="te-dash-text-secondary">From</span>
                <input
                  type="date"
                  aria-label="Custom start date"
                  value={draft.customStartDate}
                  onChange={(e) =>
                    setDraft((prev) => ({ ...prev, customStartDate: e.target.value }))
                  }
                  className="te-dash-input h-8 rounded-md border px-2 text-[12px]"
                />
              </label>
              <label className="inline-flex items-center gap-1">
                <span className="te-dash-text-secondary">To</span>
                <input
                  type="date"
                  aria-label="Custom end date"
                  value={draft.customEndDate}
                  onChange={(e) =>
                    setDraft((prev) => ({ ...prev, customEndDate: e.target.value }))
                  }
                  className="te-dash-input h-8 rounded-md border px-2 text-[12px]"
                />
              </label>
            </div>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setDraft(DEFAULT_DASHBOARD_FILTER_STATE)
              onReset()
            }}
            className="te-btn te-dash-input h-8 rounded-md border px-3 text-[12px] font-medium cursor-pointer"
          >
            Reset Filters
          </button>
          <button
            type="button"
            onClick={() => onApply(draft)}
            className="te-btn te-btn-accent h-8 rounded-md bg-[#0A66FF] px-3.5 text-[12px] font-semibold text-white hover:bg-[#0855D6] cursor-pointer"
          >
            Apply Filters
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
        <MultiCheckGroup
          title="Lead Status"
          options={options?.statuses ?? []}
          selected={draft.statuses}
          onToggle={(val) =>
            setDraft((prev) => ({ ...prev, statuses: toggleArrayItem(prev.statuses, val) }))
          }
        />

        <MultiCheckGroup
          title="Lead Owner"
          options={ownerOptions}
          selected={draft.ownerIds}
          onToggle={(val) =>
            setDraft((prev) => ({ ...prev, ownerIds: toggleArrayItem(prev.ownerIds, val) }))
          }
        />

        <MultiCheckGroup
          title="Lead Source"
          options={options?.sources ?? []}
          selected={draft.sources}
          onToggle={(val) =>
            setDraft((prev) => ({ ...prev, sources: toggleArrayItem(prev.sources, val) }))
          }
        />

        <MultiCheckGroup
          title="Service Type"
          options={options?.service_types ?? []}
          selected={draft.serviceTypes}
          onToggle={(val) =>
            setDraft((prev) => ({
              ...prev,
              serviceTypes: toggleArrayItem(prev.serviceTypes, val),
            }))
          }
        />

        <MultiCheckGroup
          title="Follow-Up Timing"
          options={FOLLOW_UP_OPTIONS.map((o) => ({ value: o.value, label: o.label }))}
          selected={draft.followUpStatuses}
          onToggle={(val) =>
            setDraft((prev) => ({
              ...prev,
              followUpStatuses: toggleArrayItem(
                prev.followUpStatuses,
                val as FollowUpFilterOption,
              ),
            }))
          }
        />

        <MultiCheckGroup
          title="Course Name"
          options={options?.courses ?? []}
          selected={draft.courses}
          onToggle={(val) =>
            setDraft((prev) => ({ ...prev, courses: toggleArrayItem(prev.courses, val) }))
          }
        />

        <MultiCheckGroup
          title="Corporate Service"
          options={options?.corporate_services ?? []}
          selected={draft.corporateServices}
          onToggle={(val) =>
            setDraft((prev) => ({
              ...prev,
              corporateServices: toggleArrayItem(prev.corporateServices, val),
            }))
          }
        />

        <MultiCheckGroup
          title="City"
          options={options?.cities ?? []}
          selected={draft.cities}
          onToggle={(val) =>
            setDraft((prev) => ({ ...prev, cities: toggleArrayItem(prev.cities, val) }))
          }
        />

        <MultiCheckGroup
          title="State"
          options={options?.states ?? []}
          selected={draft.states}
          onToggle={(val) =>
            setDraft((prev) => ({ ...prev, states: toggleArrayItem(prev.states, val) }))
          }
        />

        {isAdmin && options?.payment_statuses && (
          <MultiCheckGroup
            title="Payment Status (Admin)"
            options={options.payment_statuses}
            selected={draft.paymentStatuses}
            onToggle={(val) =>
              setDraft((prev) => ({
                ...prev,
                paymentStatuses: toggleArrayItem(prev.paymentStatuses, val),
              }))
            }
          />
        )}
      </div>
    </div>
  )
}

export function ActiveFilterChips({
  filters,
  options,
  isAdmin,
  onChangeFilters,
}: {
  filters: DashboardFilterState
  options: DashboardFilterOptions | undefined
  isAdmin: boolean
  onChangeFilters: (next: DashboardFilterState) => void
}) {
  const chips: Array<{ id: string; label: string; onRemove: () => void }> = []

  const ownerNameById = new Map((options?.owners ?? []).map((o) => [o.user_id, o.name]))
  const payLabelByKey = new Map(
    (options?.payment_statuses ?? []).map((p) => [p.value, p.label]),
  )

  for (const s of filters.statuses) {
    chips.push({
      id: `st:${s}`,
      label: `Status: ${s}`,
      onRemove: () =>
        onChangeFilters({ ...filters, statuses: filters.statuses.filter((x) => x !== s) }),
    })
  }
  for (const o of filters.ownerIds) {
    chips.push({
      id: `own:${o}`,
      label: `Owner: ${ownerNameById.get(o) ?? o}`,
      onRemove: () =>
        onChangeFilters({ ...filters, ownerIds: filters.ownerIds.filter((x) => x !== o) }),
    })
  }
  for (const src of filters.sources) {
    chips.push({
      id: `src:${src}`,
      label: `Source: ${src === '__UNSPECIFIED__' ? 'Unspecified' : src}`,
      onRemove: () =>
        onChangeFilters({ ...filters, sources: filters.sources.filter((x) => x !== src) }),
    })
  }
  for (const st of filters.serviceTypes) {
    chips.push({
      id: `svc:${st}`,
      label: `Service Type: ${st === '__UNSPECIFIED__' ? 'Unspecified' : st}`,
      onRemove: () =>
        onChangeFilters({
          ...filters,
          serviceTypes: filters.serviceTypes.filter((x) => x !== st),
        }),
    })
  }
  for (const c of filters.courses) {
    chips.push({
      id: `crs:${c}`,
      label: `Course: ${c}`,
      onRemove: () =>
        onChangeFilters({ ...filters, courses: filters.courses.filter((x) => x !== c) }),
    })
  }
  for (const cs of filters.corporateServices) {
    chips.push({
      id: `corp:${cs}`,
      label: `Corporate: ${cs}`,
      onRemove: () =>
        onChangeFilters({
          ...filters,
          corporateServices: filters.corporateServices.filter((x) => x !== cs),
        }),
    })
  }
  for (const fu of filters.followUpStatuses) {
    const lbl = FOLLOW_UP_OPTIONS.find((f) => f.value === fu)?.label ?? fu
    chips.push({
      id: `fu:${fu}`,
      label: `Follow-Up: ${lbl}`,
      onRemove: () =>
        onChangeFilters({
          ...filters,
          followUpStatuses: filters.followUpStatuses.filter((x) => x !== fu),
        }),
    })
  }
  for (const city of filters.cities) {
    chips.push({
      id: `city:${city}`,
      label: `City: ${city}`,
      onRemove: () =>
        onChangeFilters({ ...filters, cities: filters.cities.filter((x) => x !== city) }),
    })
  }
  for (const state of filters.states) {
    chips.push({
      id: `state:${state}`,
      label: `State: ${state}`,
      onRemove: () =>
        onChangeFilters({ ...filters, states: filters.states.filter((x) => x !== state) }),
    })
  }
  if (isAdmin) {
    for (const p of filters.paymentStatuses) {
      chips.push({
        id: `pay:${p}`,
        label: `Payment: ${payLabelByKey.get(p) ?? p}`,
        onRemove: () =>
          onChangeFilters({
            ...filters,
            paymentStatuses: filters.paymentStatuses.filter((x) => x !== p),
          }),
      })
    }
  }

  if (chips.length === 0) return null

  return (
    <div className="flex flex-wrap items-center gap-1.5 pt-1">
      <span className="text-[11.5px] font-semibold te-dash-text-muted mr-1">
        Active Filters:
      </span>
      {chips.map((chip) => (
        <span
          key={chip.id}
          className="te-dash-chip inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11.5px] font-medium"
        >
          <span>{chip.label}</span>
          <button
            type="button"
            onClick={chip.onRemove}
            aria-label={`Remove filter ${chip.label}`}
            className="rounded hover:bg-black/10 p-0.5 cursor-pointer"
          >
            <CloseIcon className="h-3 w-3" />
          </button>
        </span>
      ))}
    </div>
  )
}
