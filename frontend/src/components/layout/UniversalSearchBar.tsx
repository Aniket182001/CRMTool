import { useEffect, useRef, useState } from 'react'
import { universalSearchLeads } from '../../api/leads'
import type { UniversalLeadSearchItem, UniversalLeadSearchResponse } from '../../types/lead'
import { getErrorMessage } from '../../utils/errors'
import { CloseIcon, SearchIcon } from '../common/Icons'

interface UniversalSearchBarProps {
  organizationId: string
  onSelectAccessibleLead?: (item: UniversalLeadSearchItem) => void
}

const QUERY_MODE_LABEL: Record<'phone' | 'email' | 'lead_id', string> = {
  phone: 'Phone Lookup',
  email: 'Email Lookup',
  lead_id: 'Lead ID Lookup',
}

export function UniversalSearchBar({
  organizationId,
  onSelectAccessibleLead,
}: UniversalSearchBarProps) {
  const [isExpanded, setIsExpanded] = useState(false)
  const [query, setQuery] = useState('')
  const [debouncedQuery, setDebouncedQuery] = useState('')
  const [searchState, setSearchState] = useState<{
    key: string
    data: UniversalLeadSearchResponse | null
    error: string | null
  }>({
    key: '',
    data: null,
    error: null,
  })

  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!isExpanded) return
    const timer = window.setTimeout(() => {
      inputRef.current?.focus()
    }, 60)
    return () => window.clearTimeout(timer)
  }, [isExpanded])

  useEffect(() => {
    const trimmed = query.trim()
    const timer = window.setTimeout(() => {
      setDebouncedQuery(trimmed)
    }, 260)
    return () => window.clearTimeout(timer)
  }, [query])

  const requestKey = isExpanded && debouncedQuery ? `${organizationId}:${debouncedQuery}` : ''
  const isLoading = Boolean(requestKey) && searchState.key !== requestKey
  const activeData = requestKey && searchState.key === requestKey ? searchState.data : null
  const activeError = requestKey && searchState.key === requestKey ? searchState.error : null

  useEffect(() => {
    if (!organizationId || !isExpanded || !debouncedQuery) return
    const controller = new AbortController()
    const keyForCall = `${organizationId}:${debouncedQuery}`

    universalSearchLeads(organizationId, debouncedQuery, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        setSearchState({ key: keyForCall, data: res, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setSearchState({
          key: keyForCall,
          data: null,
          error: getErrorMessage(err, 'Universal search failed.'),
        })
      })

    return () => controller.abort()
  }, [organizationId, isExpanded, debouncedQuery])

  function handleExpand() {
    setIsExpanded(true)
  }

  function handleCollapse() {
    setIsExpanded(false)
    setQuery('')
    setDebouncedQuery('')
  }

  const showPopover = isExpanded && query.trim().length > 0

  return (
    <div className="relative flex items-center">
      <div
        className={`te-header-search h-9 rounded-lg border bg-white flex items-center overflow-hidden transition-[width,border-color,box-shadow] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
          isExpanded
            ? 'te-header-search-open w-[240px] sm:w-[300px] lg:w-[340px] border-[#0A66FF] shadow-xs ring-2 ring-[#1FA2FF]/20'
            : 'w-9 border-[#E5E7EB] hover:border-[#0A66FF]/50'
        }`}
      >
        {isExpanded ? (
          <span
            className="w-9 h-9 shrink-0 flex items-center justify-center text-[#0A66FF]"
            aria-hidden="true"
          >
            <SearchIcon className="h-4 w-4" />
          </span>
        ) : (
          <button
            type="button"
            onClick={handleExpand}
            aria-label="Open universal search"
            aria-expanded="false"
            title="Universal search (Phone, Email, or Lead ID)"
            className="te-btn te-header-search-btn w-9 h-9 shrink-0 rounded-lg flex items-center justify-center text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] transition-colors cursor-pointer"
          >
            <SearchIcon className="h-4 w-4" />
          </button>
        )}

        <input
          ref={inputRef}
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              e.preventDefault()
              handleCollapse()
            }
          }}
          tabIndex={isExpanded ? 0 : -1}
          aria-hidden={!isExpanded}
          aria-label="Universal search by phone, email, or Lead ID"
          placeholder="Search phone, email, or Lead ID..."
          className={`min-w-0 bg-transparent text-[13px] text-[#111827] outline-none placeholder:text-[#6B7280] transition-opacity duration-200 ${
            isExpanded ? 'flex-1 opacity-100 pr-1' : 'w-0 opacity-0 pointer-events-none'
          }`}
        />

        {isExpanded && (
          <button
            type="button"
            onClick={handleCollapse}
            aria-label="Close universal search"
            title="Close universal search"
            className="te-btn mr-1 w-7 h-7 shrink-0 rounded-md flex items-center justify-center text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] transition-colors cursor-pointer"
          >
            <CloseIcon className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      {showPopover && (
        <div
          role="region"
          aria-label="Universal search results"
          className="te-menu-surface absolute right-0 top-full mt-2 w-[310px] sm:w-[370px] z-50 rounded-xl border border-[#E5E7EB] bg-white shadow-lg overflow-hidden"
        >
          <div className="px-3.5 py-2 border-b border-[#EEF1F4] flex items-center justify-between gap-2 bg-[#F8FAFC]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#4B5563]">
              Universal Search
            </span>
            {activeData?.query_type && (
              <span className="rounded-md border border-[#BFDBFE] bg-[#EFF6FF] px-1.5 py-0.5 text-[10.5px] font-semibold text-[#0A66FF]">
                {QUERY_MODE_LABEL[activeData.query_type]}
              </span>
            )}
          </div>

          <div className="max-h-72 overflow-y-auto divide-y divide-[#EEF1F4]">
            {isLoading || query.trim() !== debouncedQuery ? (
              <div className="px-3.5 py-4 text-[12.5px] text-[#6B7280]">
                Searching organization leads...
              </div>
            ) : activeError ? (
              <div className="px-3.5 py-3 text-[12.5px] text-[#B91C1C] bg-[#FEF2F2]">
                {activeError}
              </div>
            ) : activeData?.too_broad ? (
              <div className="px-3.5 py-3.5 text-[12.5px] text-[#4B5563]">
                Enter a specific phone number (5+ digits), email address (with @), or Lead ID (e.g. LD0001).
              </div>
            ) : !activeData || activeData.items.length === 0 ? (
              <div className="px-3.5 py-4 text-[12.5px] text-[#6B7280]">
                No matching lead found in this organization.
              </div>
            ) : (
              activeData.items.map((item) => {
                const displayId = item.lead_code ?? item.id
                const content = (
                  <div className="space-y-1 text-left w-full">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[13.5px] font-semibold truncate text-[#111827]">
                        {item.full_name}
                      </span>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {item.is_archived && (
                          <span className="rounded-md px-1.5 py-0.5 text-[10px] font-medium bg-[#F3F4F6] text-[#4B5563]">
                            Archived
                          </span>
                        )}
                        <span className="rounded-md border border-[#E5E7EB]/80 bg-[#F3F4F6] px-1.5 py-0.5 font-mono text-[11px] font-medium text-[#4B5563]">
                          {displayId}
                        </span>
                      </div>
                    </div>

                    <div className="text-[12px] truncate text-[#4B5563]">
                      Owner:{' '}
                      <span className="font-medium text-[#111827]">
                        {item.owner_name ?? 'Unknown'}
                      </span>
                    </div>

                    {item.matched_field === 'phone' && item.matched_value && (
                      <div className="text-[12px] text-[#4B5563]">
                        Phone:{' '}
                        <span className="font-medium tabular-nums text-[#111827]">
                          {item.matched_value}
                        </span>
                      </div>
                    )}

                    {item.matched_field === 'email' && item.matched_value && (
                      <div className="text-[12px] truncate text-[#4B5563]">
                        Email:{' '}
                        <span className="font-medium text-[#111827]">
                          {item.matched_value}
                        </span>
                      </div>
                    )}
                  </div>
                )

                return item.has_access && onSelectAccessibleLead ? (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onSelectAccessibleLead(item)}
                    className="te-btn w-full px-3.5 py-2.5 hover:bg-[#EFF6FF]/60 transition-colors cursor-pointer block"
                  >
                    {content}
                  </button>
                ) : (
                  <div key={item.id} className="px-3.5 py-2.5">
                    {content}
                  </div>
                )
              })
            )}
          </div>
        </div>
      )}
    </div>
  )
}
