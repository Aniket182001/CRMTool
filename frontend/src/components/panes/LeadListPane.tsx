import type { KeyboardEvent } from 'react'
import type { OrganizationMemberItem } from '../../types/auth'
import {
  LEAD_SORT_FIELDS,
  type Lead,
  type LeadSortField,
  type SortOrder,
} from '../../types/lead'
import { formatCompactDateTime, isFollowUpOverdue } from '../../utils/datetime'
import { EmptyState } from '../common/EmptyState'
import {
  ArchiveIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ClockAlertIcon,
  RefreshIcon,
  SearchIcon,
} from '../common/Icons'
import { StatusBadge } from '../common/StatusBadge'

interface LeadListPaneProps {
  viewTitle: string
  leads: Lead[]
  total: number
  page: number
  pageSize: number
  selectedLeadId: string | null
  onSelectLead: (leadId: string) => void
  searchInput: string
  onSearchInputChange: (value: string) => void
  ownerIdFilter: string
  onOwnerIdFilterChange: (ownerId: string) => void
  sortBy: LeadSortField
  onSortByChange: (sortBy: LeadSortField) => void
  sortOrder: SortOrder
  onToggleSortOrder: () => void
  onPageChange: (nextPage: number) => void
  onClearFilters: () => void
  hasActiveFilters: boolean
  members: OrganizationMemberItem[]
  membersError?: string | null
  isLoading: boolean
  error: string | null
  onRetry: () => void
  widthClass?: string
}

const SORT_FIELD_LABELS: Record<LeadSortField, string> = {
  created_at: 'Created date',
  updated_at: 'Updated date',
  first_name: 'First name',
  last_name: 'Last name',
  next_follow_up: 'Follow-up date',
  status: 'Status',
  archived_at: 'Archived date',
}

function formatLeadName(lead: Lead): string {
  return lead.last_name ? `${lead.first_name} ${lead.last_name}` : lead.first_name
}

export function LeadListPane({
  viewTitle,
  leads,
  total,
  page,
  pageSize,
  selectedLeadId,
  onSelectLead,
  searchInput,
  onSearchInputChange,
  ownerIdFilter,
  onOwnerIdFilterChange,
  sortBy,
  onSortByChange,
  sortOrder,
  onToggleSortOrder,
  onPageChange,
  onClearFilters,
  hasActiveFilters,
  members,
  membersError = null,
  isLoading,
  error,
  onRetry,
  widthClass = 'w-[284px] shrink-0 border-r',
}: LeadListPaneProps) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  function handleSearchKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return
    if (event.key === 'Escape' && searchInput) {
      event.preventDefault()
      onSearchInputChange('')
    }
  }

  return (
    <section
      aria-label="Lead List"
      className={`${widthClass} bg-white border-[#E5E7EB] flex flex-col min-h-0`}
    >
      <div className="px-3.5 pt-3.5 pb-3 border-b border-[#E5E7EB] bg-white space-y-2.5 shrink-0">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <h2 className="text-[14px] font-semibold tracking-[-0.01em] truncate text-[#111827]">
              {viewTitle}
            </h2>
            <span className="shrink-0 rounded-md border border-[#E5E7EB] bg-[#F8FAFC] px-2 py-0.5 text-[11px] font-semibold tabular-nums text-[#4B5563]">
              {total}
            </span>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {hasActiveFilters && (
              <button
                type="button"
                onClick={onClearFilters}
                className="te-btn rounded-lg border border-[#BFDBFE] bg-[#EFF6FF] px-2 py-1 text-[11px] font-semibold text-[#0A66FF] hover:bg-[#DBEAFE]/70 transition-colors cursor-pointer"
              >
                Reset
              </button>
            )}
            <button
              type="button"
              onClick={onRetry}
              title="Refresh list"
              aria-label="Refresh leads"
              className="te-btn rounded-lg border border-[#E5E7EB] bg-white p-1.5 text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] transition-colors cursor-pointer"
            >
              <RefreshIcon className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        <search>
          <div className="relative">
            <SearchIcon className="h-3.5 w-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-[#6B7280] pointer-events-none" />
            <input
              type="search"
              value={searchInput}
              onChange={(e) => onSearchInputChange(e.target.value)}
              onKeyDown={handleSearchKeyDown}
              placeholder="Search ID, name, phone, email..."
              aria-label="Search leads"
              className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white focus:border-[#0A66FF] pl-8 pr-2.5 py-1.5 text-[13px] text-[#111827] placeholder:text-[#6B7280] transition-colors"
            />
          </div>
        </search>

        <div className="grid grid-cols-[1fr_1fr_auto] gap-1.5">
          <select
            aria-label="Filter by owner"
            value={ownerIdFilter}
            onChange={(e) => onOwnerIdFilterChange(e.target.value)}
            className="te-input min-w-0 rounded-lg border border-[#E5E7EB] bg-white px-2 py-1.5 text-[12px] text-[#111827] focus:border-[#0A66FF]"
          >
            <option value="">{membersError ? 'Owners unavailable' : 'All owners'}</option>
            {members.map((member) => (
              <option key={member.user_id} value={member.user_id}>
                {member.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Sort leads by"
            value={sortBy}
            onChange={(e) => onSortByChange(e.target.value as LeadSortField)}
            className="te-input min-w-0 rounded-lg border border-[#E5E7EB] bg-white px-2 py-1.5 text-[12px] text-[#111827] focus:border-[#0A66FF]"
          >
            {LEAD_SORT_FIELDS.map((field) => (
              <option key={field} value={field}>
                {SORT_FIELD_LABELS[field]}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={onToggleSortOrder}
            title={sortOrder === 'desc' ? 'Descending order (switch to ascending)' : 'Ascending order (switch to descending)'}
            aria-label={`Sort order: ${sortOrder === 'desc' ? 'descending' : 'ascending'}`}
            className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] transition-colors cursor-pointer"
          >
            {sortOrder === 'desc' ? 'Desc' : 'Asc'}
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto te-scroll-pane bg-[#F6F7F8]">
        {isLoading && leads.length === 0 ? (
          <div className="p-2.5 space-y-2" aria-busy="true" aria-label="Loading leads">
            {Array.from({ length: 6 }).map((_, idx) => (
              <div
                key={idx}
                className="rounded-xl border border-[#E5E7EB] bg-white p-3 space-y-2 animate-pulse"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="h-4 w-24 rounded bg-[#F0F2F5]" />
                  <div className="h-4 w-16 rounded bg-[#F0F2F5]" />
                </div>
                <div className="h-3.5 w-2/3 rounded bg-[#F0F2F5]" />
                <div className="h-3 w-1/2 rounded bg-[#F0F2F5]" />
              </div>
            ))}
          </div>
        ) : error && leads.length === 0 ? (
          <EmptyState
            title="Could not load leads"
            description={error}
            actionLabel="Try again"
            onAction={onRetry}
          />
        ) : leads.length === 0 ? (
          <EmptyState
            title="No leads found"
            description={
              hasActiveFilters
                ? 'Try clearing your search or owner filter to see more leads.'
                : 'No leads exist in this view yet.'
            }
            actionLabel={hasActiveFilters ? 'Clear filters' : undefined}
            onAction={hasActiveFilters ? onClearFilters : undefined}
          />
        ) : (
          <div className="p-2.5 space-y-2">
            {leads.map((lead) => {
              const isSelected = lead.id === selectedLeadId
              const overdue = !lead.archived_at && isFollowUpOverdue(lead.next_follow_up)
              const subtitleExtra =
                lead.service_type || lead.course || lead.role || lead.company_institute

              return (
                <button
                  key={lead.id}
                  type="button"
                  onClick={() => onSelectLead(lead.id)}
                  aria-current={isSelected ? 'true' : undefined}
                  className={`te-btn group relative w-full text-left rounded-xl border bg-white p-3 transition-all cursor-pointer overflow-hidden ${
                    isSelected
                      ? 'border-[#0A66FF] shadow-[0_2px_6px_rgba(10,102,255,0.08)] ring-1 ring-[#BFDBFE]'
                      : 'border-[#E5E7EB] hover:border-[#BFDBFE] hover:shadow-[0_1px_3px_rgba(17,24,39,0.05)]'
                  }`}
                  style={
                    isSelected
                      ? {
                          backgroundImage:
                            'linear-gradient(180deg, rgba(239, 246, 255, 0.7) 0%, rgba(255, 255, 255, 0.96) 100%)',
                        }
                      : undefined
                  }
                >
                  {isSelected && (
                    <span
                      className="absolute left-0 top-2.5 bottom-2.5 w-[3px] rounded-r bg-[linear-gradient(180deg,#1FA2FF_0%,#0A66FF_100%)]"
                      aria-hidden="true"
                    />
                  )}

                  <div className="flex items-center justify-between gap-2">
                    {lead.lead_code ? (
                      <span className="inline-flex items-center rounded-md bg-[#F3F4F6] border border-[#E5E7EB]/80 px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-[#4B5563] truncate">
                        {lead.lead_code}
                      </span>
                    ) : (
                      <span />
                    )}
                    <StatusBadge status={lead.status} compact />
                  </div>

                  <div className="mt-2 text-[13.5px] leading-snug font-semibold text-[#111827] truncate">
                    {formatLeadName(lead)}
                  </div>

                  <div className="mt-0.5 text-[12px] text-[#4B5563] truncate">
                    <span className="tabular-nums font-medium text-[#1F2937]">{lead.phone_1}</span>
                    {subtitleExtra ? ` · ${subtitleExtra}` : ''}
                  </div>

                  <div className="border-t border-[#F0F2F5] pt-2 mt-2 flex items-center justify-between gap-2 text-[11px]">
                    {lead.archived_at ? (
                      <span className="inline-flex items-center gap-1 rounded-md bg-[#F3F4F6] px-1.5 py-0.5 font-medium text-[#4B5563]">
                        <ArchiveIcon className="h-3 w-3 shrink-0" />
                        Archived
                      </span>
                    ) : (
                      <span
                        className={`inline-flex items-center gap-1 min-w-0 truncate tabular-nums ${
                          overdue ? 'font-semibold text-[#B91C1C]' : 'text-[#4B5563]'
                        }`}
                      >
                        <ClockAlertIcon
                          className={`h-3 w-3 shrink-0 ${
                            overdue ? 'text-[#DC2626]' : 'text-[#6B7280]'
                          }`}
                        />
                        <span className="truncate">
                          {lead.next_follow_up
                            ? `${overdue ? 'Overdue: ' : 'Next: '}${formatCompactDateTime(lead.next_follow_up)}`
                            : 'No follow-up'}
                        </span>
                      </span>
                    )}

                    {lead.current_user_permission && (
                      <span className="shrink-0 rounded bg-[#F8FAFC] px-1.5 py-0.5 uppercase tracking-wide text-[10px] font-semibold text-[#4B5563]">
                        {lead.current_user_permission}
                      </span>
                    )}
                  </div>
                </button>
              )
            })}
          </div>
        )}
      </div>

      {error && leads.length > 0 && (
        <div className="px-3 py-2 border-t border-[#FECACA] bg-[#FEF2F2] text-[12px] text-[#B91C1C] flex items-center justify-between gap-2">
          <span className="truncate">{error}</span>
          <button
            type="button"
            onClick={onRetry}
            className="shrink-0 font-semibold underline cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}

      <div className="px-3.5 py-2.5 border-t border-[#E5E7EB] bg-white flex items-center justify-between gap-2 text-[12px] text-[#4B5563] shrink-0">
        <span className="tabular-nums font-medium">
          Page {page} of {totalPages}
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => onPageChange(page - 1)}
            disabled={page <= 1 || isLoading}
            aria-label="Previous page"
            className="te-btn rounded-lg border border-[#E5E7EB] bg-white p-1 text-[#111827] disabled:opacity-40 hover:bg-[#F8FAFC] transition-colors cursor-pointer disabled:cursor-default"
          >
            <ChevronLeftIcon className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => onPageChange(page + 1)}
            disabled={page >= totalPages || isLoading}
            aria-label="Next page"
            className="te-btn rounded-lg border border-[#E5E7EB] bg-white p-1 text-[#111827] disabled:opacity-40 hover:bg-[#F8FAFC] transition-colors cursor-pointer disabled:cursor-default"
          >
            <ChevronRightIcon className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </section>
  )
}
