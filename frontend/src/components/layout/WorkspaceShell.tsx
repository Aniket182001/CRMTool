import { useCallback, useEffect, useMemo, useState } from 'react'
import { listOrganizationMembers } from '../../api/auth'
import { ApiError } from '../../api/client'
import { getDashboardMetrics } from '../../api/dashboard'
import { listArchivedLeads, listLeads, listLeadServiceTypes } from '../../api/leads'
import { useAuth } from '../../context/auth-context'
import type { OrganizationMemberItem } from '../../types/auth'
import type { DashboardMetricsResponse } from '../../types/dashboard'
import type {
  Lead,
  LeadSortField,
  SortOrder,
  UniversalLeadSearchItem,
} from '../../types/lead'
import { getErrorMessage } from '../../utils/errors'
import { useViewportTier } from '../../utils/viewport'
import { DrawerDialog } from '../common/DrawerDialog'
import { EmptyState } from '../common/EmptyState'
import { ChevronLeftIcon, CloseIcon } from '../common/Icons'
import { StatusBadge } from '../common/StatusBadge'
import { AddLeadModal } from '../modals/AddLeadModal'
import { BulkMessagingModal } from '../modals/BulkMessagingModal'
import { ShareAccessModal } from '../modals/ShareAccessModal'
import { TemplateManagerModal } from '../modals/TemplateManagerModal'
import { TransferOwnerModal } from '../modals/TransferOwnerModal'
import { AdminManagementPage } from '../pages/AdminManagementPage'
import { ActivityConsolePane } from '../panes/ActivityConsolePane'
import { ClientDetailsPane } from '../panes/ClientDetailsPane'
import { LeadListPane } from '../panes/LeadListPane'
import { type NavFilter, StatusNavRail } from '../panes/StatusNavRail'
import { TopHeader } from './TopHeader'

const PAGE_SIZE = 25

function getViewTitle(filter: NavFilter): string {
  switch (filter.type) {
    case 'all':
      return 'All Leads'
    case 'status':
      return filter.status
    case 'upcoming':
      return 'Upcoming Follow-Ups'
    case 'overdue':
      return 'Overdue Follow-Ups'
    case 'archived':
      return 'Archived Leads'
  }
}

export function WorkspaceShell() {
  const { user, activeOrg, requestSwitchOrganization } = useAuth()
  const organizationId = activeOrg?.organization_id ?? ''
  const isOrgAdmin = activeOrg?.role === 'ADMIN'
  const currentUserId = user?.id ?? ''
  const canSwitchOrg = (user?.memberships.length ?? 0) > 1

  const viewport = useViewportTier()
  const [isRailCollapsed, setIsRailCollapsed] = useState(false)
  const [isDetailsDrawerOpen, setIsDetailsDrawerOpen] = useState(false)
  const [mobileView, setMobileView] = useState<'list' | 'detail'>('list')
  const [mobileTab, setMobileTab] = useState<'activity' | 'details'>('activity')

  const [activeFilter, setActiveFilter] = useState<NavFilter>({ type: 'all' })
  const [page, setPage] = useState(1)
  const [searchInput, setSearchInput] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [ownerIdFilter, setOwnerIdFilter] = useState('')
  const [sortBy, setSortBy] = useState<LeadSortField>('created_at')
  const [sortOrder, setSortOrder] = useState<SortOrder>('desc')

  const [leadsNonce, setLeadsNonce] = useState(0)
  const [metricsNonce, setMetricsNonce] = useState(0)
  const [membersNonce, setMembersNonce] = useState(0)
  const [archivedCountNonce, setArchivedCountNonce] = useState(0)

  const [workspaceNotice, setWorkspaceNotice] = useState<string | null>(null)
  const [orgNotFound, setOrgNotFound] = useState(false)

  const [metricsState, setMetricsState] = useState<{
    key: string
    data: DashboardMetricsResponse | null
    error: string | null
  }>({
    key: '',
    data: null,
    error: null,
  })

  const [membersState, setMembersState] = useState<{
    key: string
    items: OrganizationMemberItem[]
    error: string | null
  }>({
    key: '',
    items: [],
    error: null,
  })

  const [archivedCountState, setArchivedCountState] = useState<{
    key: string
    count: number | null
    error: string | null
  }>({
    key: '',
    count: null,
    error: null,
  })

  const [serviceTypes, setServiceTypes] = useState<string[]>([])

  const [leadsState, setLeadsState] = useState<{
    key: string
    items: Lead[]
    total: number
    error: string | null
  }>({
    key: '',
    items: [],
    total: 0,
    error: null,
  })
  const [selectedLeadId, setSelectedLeadId] = useState<string | null>(null)

  const [isAddModalOpen, setIsAddModalOpen] = useState(false)
  const [isShareModalOpen, setIsShareModalOpen] = useState(false)
  const [isTransferModalOpen, setIsTransferModalOpen] = useState(false)
  const [isTemplateManagerOpen, setIsTemplateManagerOpen] = useState(false)
  const [isBulkMessagingOpen, setIsBulkMessagingOpen] = useState(false)
  const [activePage, setActivePage] = useState<'crm' | 'admin'>('crm')
  const [bulkInitialTemplateId, setBulkInitialTemplateId] = useState<string | undefined>(undefined)

  const metricsQueryKey = `${organizationId}:${metricsNonce}`
  const isMetricsLoading = Boolean(organizationId) && metricsState.key !== metricsQueryKey
  const metrics = metricsState.data
  const metricsError = metricsState.key === metricsQueryKey ? metricsState.error : null

  const membersQueryKey = `${organizationId}:${membersNonce}`
  const members = membersState.items
  const membersError = membersState.key === membersQueryKey ? membersState.error : null

  const archivedCountQueryKey = `${organizationId}:${archivedCountNonce}`

  const leadsQueryKey = useMemo(
    () =>
      JSON.stringify([
        organizationId,
        activeFilter,
        page,
        debouncedSearch,
        ownerIdFilter,
        sortBy,
        sortOrder,
        leadsNonce,
      ]),
    [
      organizationId,
      activeFilter,
      page,
      debouncedSearch,
      ownerIdFilter,
      sortBy,
      sortOrder,
      leadsNonce,
    ],
  )
  const isLeadsLoading = Boolean(organizationId) && leadsState.key !== leadsQueryKey
  const leads = leadsState.items
  const totalLeads = leadsState.total
  const leadsError = leadsState.key === leadsQueryKey ? leadsState.error : null

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim())
      setPage(1)
    }, 350)
    return () => window.clearTimeout(timer)
  }, [searchInput])

  // Independent resource 1: Dashboard metrics
  useEffect(() => {
    if (!organizationId) return
    const controller = new AbortController()

    getDashboardMetrics(organizationId, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        setMetricsState({ key: metricsQueryKey, data: res, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err instanceof ApiError && err.status === 404) {
          setOrgNotFound(true)
        }
        setMetricsState({
          key: metricsQueryKey,
          data: null,
          error: getErrorMessage(err, 'Unable to load dashboard counts.'),
        })
      })

    return () => controller.abort()
  }, [organizationId, metricsQueryKey])

  // Independent resource 2: Organization member directory
  useEffect(() => {
    if (!organizationId) return
    const controller = new AbortController()

    listOrganizationMembers(organizationId, controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setMembersState({ key: membersQueryKey, items, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err instanceof ApiError && err.status === 404) {
          setOrgNotFound(true)
        }
        setMembersState((prev) => ({
          key: membersQueryKey,
          items: prev.items,
          error: getErrorMessage(err, 'Unable to load organization members.'),
        }))
      })

    return () => controller.abort()
  }, [organizationId, membersQueryKey])

  // Independent resource 3: Archived lead count
  useEffect(() => {
    if (!organizationId) return
    const controller = new AbortController()

    listArchivedLeads(organizationId, { page: 1, page_size: 1 }, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) return
        setArchivedCountState({ key: archivedCountQueryKey, count: res.total, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setArchivedCountState({
          key: archivedCountQueryKey,
          count: null,
          error: getErrorMessage(err, 'Unable to load archived count.'),
        })
      })

    return () => controller.abort()
  }, [organizationId, archivedCountQueryKey])

  // Independent resource 4: Existing service type suggestions for the org
  useEffect(() => {
    if (!organizationId) return
    const controller = new AbortController()

    listLeadServiceTypes(organizationId, controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setServiceTypes(items)
      })
      .catch(() => {
        // Non-blocking suggestion list; fail silently so manual entry remains unhindered
      })

    return () => controller.abort()
  }, [organizationId, leadsNonce])

  // Lead list query
  useEffect(() => {
    if (!organizationId) return
    const controller = new AbortController()

    const request =
      activeFilter.type === 'archived'
        ? listArchivedLeads(
            organizationId,
            {
              page,
              page_size: PAGE_SIZE,
              search: debouncedSearch || undefined,
              owner_id: ownerIdFilter || undefined,
              sort_by: sortBy,
              sort_order: sortOrder,
            },
            controller.signal,
          )
        : listLeads(
            organizationId,
            {
              page,
              page_size: PAGE_SIZE,
              search: debouncedSearch || undefined,
              owner_id: ownerIdFilter || undefined,
              status: activeFilter.type === 'status' ? activeFilter.status : undefined,
              follow_up_status:
                activeFilter.type === 'upcoming'
                  ? 'upcoming'
                  : activeFilter.type === 'overdue'
                    ? 'overdue'
                    : undefined,
              sort_by: sortBy,
              sort_order: sortOrder,
            },
            controller.signal,
          )

    request
      .then((res) => {
        if (controller.signal.aborted) return
        setOrgNotFound(false)
        setLeadsState({
          key: leadsQueryKey,
          items: res.items,
          total: res.total,
          error: null,
        })
        if (activeFilter.type === 'archived' && !debouncedSearch && !ownerIdFilter) {
          setArchivedCountState({
            key: archivedCountQueryKey,
            count: res.total,
            error: null,
          })
        }
        setSelectedLeadId((prev) => {
          if (res.items.length === 0) return null
          if (prev && res.items.some((item) => item.id === prev)) return prev
          return res.items[0].id
        })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        if (err instanceof ApiError && err.status === 404) {
          setOrgNotFound(true)
        }
        setLeadsState((prev) => ({
          key: leadsQueryKey,
          items: prev.items,
          total: prev.total,
          error: getErrorMessage(err, 'Unable to load leads.'),
        }))
      })

    return () => controller.abort()
  }, [
    organizationId,
    activeFilter,
    page,
    debouncedSearch,
    ownerIdFilter,
    sortBy,
    sortOrder,
    leadsQueryKey,
    archivedCountQueryKey,
  ])

  const memberNameById = useMemo(() => {
    const map: Record<string, string> = {}
    for (const member of members) {
      map[member.user_id] = member.name
    }
    return map
  }, [members])

  const selectedLead = useMemo(
    () => leads.find((item) => item.id === selectedLeadId) ?? null,
    [leads, selectedLeadId],
  )

  function handleSelectFilter(filter: NavFilter) {
    setActiveFilter(filter)
    setPage(1)
    if (viewport === 'mobile') {
      setMobileView('list')
    }
  }

  function handleSelectLead(leadId: string) {
    setSelectedLeadId(leadId)
    if (viewport === 'mobile') {
      setMobileView('detail')
      setMobileTab('activity')
    }
  }

  function handleOwnerFilterChange(ownerId: string) {
    setOwnerIdFilter(ownerId)
    setPage(1)
  }

  function handleSortByChange(nextSortBy: LeadSortField) {
    setSortBy(nextSortBy)
    setPage(1)
  }

  function handleToggleSortOrder() {
    setSortOrder((prev) => (prev === 'desc' ? 'asc' : 'desc'))
    setPage(1)
  }

  function handleClearFilters() {
    setSearchInput('')
    setDebouncedSearch('')
    setOwnerIdFilter('')
    setPage(1)
  }

  function handleSelectUniversalLead(item: UniversalLeadSearchItem) {
    const lookupToken = item.lead_code ?? item.id
    setActiveFilter(item.is_archived ? { type: 'archived' } : { type: 'all' })
    setOwnerIdFilter('')
    setSearchInput(lookupToken)
    setDebouncedSearch(lookupToken)
    setPage(1)
    setSelectedLeadId(item.id)
    if (viewport === 'mobile') {
      setMobileView('detail')
      setMobileTab('activity')
    }
  }

  function handleRetryAll() {
    setOrgNotFound(false)
    setLeadsNonce((n) => n + 1)
    setMetricsNonce((n) => n + 1)
    setMembersNonce((n) => n + 1)
    setArchivedCountNonce((n) => n + 1)
  }

  const handleLeadNotFound = useCallback((leadId: string) => {
    setIsShareModalOpen(false)
    setIsTransferModalOpen(false)
    setIsDetailsDrawerOpen(false)
    setWorkspaceNotice('That lead is no longer available or your access was removed.')
    setLeadsState((prev) => {
      const remaining = prev.items.filter((item) => item.id !== leadId)
      setSelectedLeadId((curr) => (curr === leadId ? (remaining[0]?.id ?? null) : curr))
      return {
        ...prev,
        items: remaining,
        total: Math.max(0, prev.total - 1),
      }
    })
    setLeadsNonce((n) => n + 1)
    setMetricsNonce((n) => n + 1)
  }, [])

  function handleLeadCreated(created: Lead) {
    setActiveFilter({ type: 'all' })
    setSearchInput('')
    setDebouncedSearch('')
    setOwnerIdFilter('')
    setSortBy('created_at')
    setSortOrder('desc')
    setPage(1)
    setSelectedLeadId(created.id)
    if (viewport === 'mobile') {
      setMobileView('detail')
      setMobileTab('activity')
    }
    setLeadsNonce((n) => n + 1)
    setMetricsNonce((n) => n + 1)
  }

  function handleLeadUpdated(updated: Lead) {
    setLeadsState((prev) => ({
      ...prev,
      items: prev.items.map((item) => (item.id === updated.id ? updated : item)),
    }))
    setLeadsNonce((n) => n + 1)
    setMetricsNonce((n) => n + 1)
  }

  function handleLeadArchivedOrRestored(updated: Lead, action: 'archive' | 'restore') {
    const removesFromCurrentView =
      (action === 'archive' && activeFilter.type !== 'archived') ||
      (action === 'restore' && activeFilter.type === 'archived')

    if (removesFromCurrentView) {
      setIsDetailsDrawerOpen(false)
      setLeadsState((prev) => {
        const remaining = prev.items.filter((item) => item.id !== updated.id)
        setSelectedLeadId((curr) => {
          if (curr !== updated.id) return curr
          return remaining[0]?.id ?? null
        })
        return {
          ...prev,
          items: remaining,
          total: Math.max(0, prev.total - 1),
        }
      })
    } else {
      setLeadsState((prev) => ({
        ...prev,
        items: prev.items.map((item) => (item.id === updated.id ? updated : item)),
      }))
    }

    setLeadsNonce((n) => n + 1)
    setMetricsNonce((n) => n + 1)
    setArchivedCountNonce((n) => n + 1)
  }

  function handleOwnershipTransferred(updated: Lead) {
    const callerStillOwnsOrAdmin = isOrgAdmin || updated.owner_id === currentUserId
    if (callerStillOwnsOrAdmin) {
      setLeadsState((prev) => ({
        ...prev,
        items: prev.items.map((item) => (item.id === updated.id ? updated : item)),
      }))
    } else {
      setIsDetailsDrawerOpen(false)
    }
    setLeadsNonce((n) => n + 1)
    setMetricsNonce((n) => n + 1)
  }

  const selectedOwnerName = selectedLead
    ? memberNameById[selectedLead.owner_id] ??
      (membersError ? 'Owner unavailable' : selectedLead.owner_id)
    : ''
  const selectedLeadName = selectedLead
    ? selectedLead.last_name
      ? `${selectedLead.first_name} ${selectedLead.last_name}`
      : selectedLead.first_name
    : ''

  const showSidebarRail = viewport === 'xl' || (viewport === 'lg' && !isRailCollapsed)
  const showStripRail = viewport === 'md' || viewport === 'mobile'
  const showMobileDetail =
    viewport === 'mobile' && mobileView === 'detail' && selectedLead !== null

  const leadListWidthClass =
    viewport === 'xl'
      ? 'w-[284px] shrink-0 border-r border-[#E5E7EB]'
      : viewport === 'lg'
        ? 'w-[244px] shrink-0 border-r border-[#E5E7EB]'
        : viewport === 'md'
          ? 'w-[256px] shrink-0 border-r border-[#E5E7EB]'
          : 'w-full flex-1 border-r-0'

  return (
    <div className="te-workspace h-dvh flex flex-col overflow-hidden bg-[#F6F7F8]">
      <TopHeader
        overdueCount={metrics?.follow_up_metrics.overdue}
        onSelectOverdue={() => {
          setActivePage('crm')
          handleSelectFilter({ type: 'overdue' })
        }}
        onOpenAddLead={() => setIsAddModalOpen(true)}
        onSelectUniversalLead={(item) => {
          setActivePage('crm')
          handleSelectUniversalLead(item)
        }}
        onOpenAdminManagement={isOrgAdmin ? () => setActivePage('admin') : undefined}
        isAdminPageActive={isOrgAdmin && activePage === 'admin'}
        onOpenTemplates={() => setIsTemplateManagerOpen(true)}
        onOpenBulkMessaging={() => {
          setBulkInitialTemplateId(undefined)
          setIsBulkMessagingOpen(true)
        }}
        showRailToggle={viewport === 'lg' && activePage === 'crm'}
        isRailCollapsed={isRailCollapsed}
        onToggleRail={() => setIsRailCollapsed((prev) => !prev)}
      />

      {orgNotFound && (
        <div
          role="alert"
          className="px-4 py-2.5 border-b bg-[#FEF2F2] border-[#FECACA] text-[12.5px] text-[#991B1B] flex flex-wrap items-center justify-between gap-2 shrink-0"
        >
          <span>This organization is no longer accessible or was not found.</span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleRetryAll}
              className="font-semibold underline cursor-pointer"
            >
              Retry
            </button>
            {canSwitchOrg && (
              <button
                type="button"
                onClick={requestSwitchOrganization}
                className="rounded-lg border border-[#FCA5A5] bg-white px-2.5 py-1 text-[12px] font-semibold text-[#991B1B] cursor-pointer"
              >
                Switch organization
              </button>
            )}
          </div>
        </div>
      )}

      {workspaceNotice && (
        <div
          role="status"
          aria-live="polite"
          className="px-4 py-2 border-b bg-[#FFFBEB] border-[#FDE68A] text-[12.5px] text-[#92400E] flex items-center justify-between gap-2 shrink-0"
        >
          <span>{workspaceNotice}</span>
          <button
            type="button"
            onClick={() => setWorkspaceNotice(null)}
            aria-label="Dismiss notice"
            className="rounded p-1 hover:bg-black/[0.05] cursor-pointer"
          >
            <CloseIcon className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {isOrgAdmin && activePage === 'admin' ? (
        <AdminManagementPage
          organizationId={organizationId}
          organizationName={activeOrg?.organization_name ?? 'Organization'}
          currentUserId={currentUserId}
          onBackToWorkspace={() => setActivePage('crm')}
          onUsersChanged={() => {
            setMembersNonce((n) => n + 1)
            setLeadsNonce((n) => n + 1)
          }}
        />
      ) : (
        <>
          {showStripRail && (
            <StatusNavRail
              variant="strip"
              activeFilter={activeFilter}
              onSelectFilter={handleSelectFilter}
              metrics={metrics}
              archivedTotal={archivedCountState.count}
              isMetricsLoading={isMetricsLoading}
              metricsError={metricsError}
              onRetryMetrics={() => setMetricsNonce((n) => n + 1)}
            />
          )}

          {viewport === 'mobile' ? (
        <div className="flex-1 min-h-0 flex flex-col">
          {showMobileDetail && selectedLead ? (
            <>
              <div className="bg-white border-b border-[#E5E7EB] px-3 py-2.5 space-y-2 shrink-0">
                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => setMobileView('list')}
                    className="te-btn inline-flex items-center gap-1 rounded-lg border border-[#E5E7EB] bg-white px-2.5 py-1 text-[12px] font-medium text-[#111827] hover:bg-[#F8FAFC] shrink-0 cursor-pointer"
                  >
                    <ChevronLeftIcon className="h-3.5 w-3.5" />
                    Leads
                  </button>
                  <span className="text-[14px] font-semibold truncate flex-1 text-[#111827]">
                    {selectedLeadName}
                  </span>
                  <StatusBadge status={selectedLead.status} compact />
                </div>

                <div
                  role="tablist"
                  aria-label="Lead view sections"
                  className="grid grid-cols-2 rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] p-0.5"
                >
                  <button
                    type="button"
                    role="tab"
                    aria-selected={mobileTab === 'activity'}
                    onClick={() => setMobileTab('activity')}
                    className={`te-btn rounded-md py-1.5 text-[12px] font-semibold transition-all cursor-pointer ${
                      mobileTab === 'activity'
                        ? 'bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] text-white shadow-[0_3px_10px_rgba(10,102,255,0.22)]'
                        : 'text-[#4B5563] hover:text-[#111827]'
                    }`}
                  >
                    Activity &amp; Follow-Up
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={mobileTab === 'details'}
                    onClick={() => setMobileTab('details')}
                    className={`te-btn rounded-md py-1.5 text-[12px] font-semibold transition-all cursor-pointer ${
                      mobileTab === 'details'
                        ? 'bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] text-white shadow-[0_3px_10px_rgba(10,102,255,0.22)]'
                        : 'text-[#4B5563] hover:text-[#111827]'
                    }`}
                  >
                    Client Details
                  </button>
                </div>
              </div>

              {mobileTab === 'activity' ? (
                <ActivityConsolePane
                  key={selectedLead.id}
                  organizationId={organizationId}
                  lead={selectedLead}
                  ownerName={selectedOwnerName}
                  serviceTypeSuggestions={serviceTypes}
                  onLeadUpdated={handleLeadUpdated}
                  onServiceAdded={() => setLeadsNonce((n) => n + 1)}
                  onLeadNotFound={handleLeadNotFound}
                  compactHeader
                />
              ) : (
                <ClientDetailsPane
                  variant="panel"
                  organizationId={organizationId}
                  lead={selectedLead}
                  memberNameById={memberNameById}
                  membersError={membersError}
                  onRetryMembers={() => setMembersNonce((n) => n + 1)}
                  serviceTypeSuggestions={serviceTypes}
                  onLeadUpdated={handleLeadUpdated}
                  onLeadArchivedOrRestored={handleLeadArchivedOrRestored}
                  onLeadNotFound={handleLeadNotFound}
                  onOpenShareModal={() => setIsShareModalOpen(true)}
                  onOpenTransferModal={() => setIsTransferModalOpen(true)}
                />
              )}
            </>
          ) : (
            <LeadListPane
              widthClass={leadListWidthClass}
              viewTitle={getViewTitle(activeFilter)}
              leads={leads}
              total={totalLeads}
              page={page}
              pageSize={PAGE_SIZE}
              selectedLeadId={selectedLeadId}
              onSelectLead={handleSelectLead}
              searchInput={searchInput}
              onSearchInputChange={setSearchInput}
              ownerIdFilter={ownerIdFilter}
              onOwnerIdFilterChange={handleOwnerFilterChange}
              sortBy={sortBy}
              onSortByChange={handleSortByChange}
              sortOrder={sortOrder}
              onToggleSortOrder={handleToggleSortOrder}
              onPageChange={setPage}
              onClearFilters={handleClearFilters}
              hasActiveFilters={Boolean(searchInput.trim() || ownerIdFilter)}
              members={members}
              membersError={membersError}
              isLoading={isLeadsLoading}
              error={leadsError}
              onRetry={handleRetryAll}
            />
          )}
        </div>
      ) : (
        <div className="te-workspace-body flex-1 min-h-0 flex">
          {showSidebarRail && (
            <StatusNavRail
              variant="sidebar"
              activeFilter={activeFilter}
              onSelectFilter={handleSelectFilter}
              metrics={metrics}
              archivedTotal={archivedCountState.count}
              isMetricsLoading={isMetricsLoading}
              metricsError={metricsError}
              onRetryMetrics={() => setMetricsNonce((n) => n + 1)}
            />
          )}

          <LeadListPane
            widthClass={leadListWidthClass}
            viewTitle={getViewTitle(activeFilter)}
            leads={leads}
            total={totalLeads}
            page={page}
            pageSize={PAGE_SIZE}
            selectedLeadId={selectedLeadId}
            onSelectLead={handleSelectLead}
            searchInput={searchInput}
            onSearchInputChange={setSearchInput}
            ownerIdFilter={ownerIdFilter}
            onOwnerIdFilterChange={handleOwnerFilterChange}
            sortBy={sortBy}
            onSortByChange={handleSortByChange}
            sortOrder={sortOrder}
            onToggleSortOrder={handleToggleSortOrder}
            onPageChange={setPage}
            onClearFilters={handleClearFilters}
            hasActiveFilters={Boolean(searchInput.trim() || ownerIdFilter)}
            members={members}
            membersError={membersError}
            isLoading={isLeadsLoading}
            error={leadsError}
            onRetry={handleRetryAll}
          />

          {selectedLead ? (
            <ActivityConsolePane
              key={selectedLead.id}
              organizationId={organizationId}
              lead={selectedLead}
              ownerName={selectedOwnerName}
              serviceTypeSuggestions={serviceTypes}
              onLeadUpdated={handleLeadUpdated}
              onServiceAdded={() => setLeadsNonce((n) => n + 1)}
              onLeadNotFound={handleLeadNotFound}
              onOpenDetailsDrawer={
                viewport === 'md' ? () => setIsDetailsDrawerOpen(true) : undefined
              }
            />
          ) : (
            <main
              aria-label="Lead Workspace"
              className="te-pane te-pane-empty flex-1 min-w-0 flex items-center justify-center bg-[#F6F7F8]"
            >
              <EmptyState
                title="No lead selected"
                description="Choose a lead from the list to view activity and post comments, or click Add Lead to create one."
              />
            </main>
          )}

          {(viewport === 'xl' || viewport === 'lg') && (
            <ClientDetailsPane
              variant="sidebar"
              organizationId={organizationId}
              lead={selectedLead}
              memberNameById={memberNameById}
              membersError={membersError}
              onRetryMembers={() => setMembersNonce((n) => n + 1)}
              serviceTypeSuggestions={serviceTypes}
              onLeadUpdated={handleLeadUpdated}
              onLeadArchivedOrRestored={handleLeadArchivedOrRestored}
              onLeadNotFound={handleLeadNotFound}
              onOpenShareModal={() => setIsShareModalOpen(true)}
              onOpenTransferModal={() => setIsTransferModalOpen(true)}
            />
          )}
        </div>
      )}

      {viewport === 'md' && (
        <DrawerDialog
          open={isDetailsDrawerOpen && selectedLead !== null}
          onClose={() => setIsDetailsDrawerOpen(false)}
          ariaLabel="Client Details Drawer"
        >
          <ClientDetailsPane
            variant="drawer"
            onCloseDrawer={() => setIsDetailsDrawerOpen(false)}
            organizationId={organizationId}
            lead={selectedLead}
            memberNameById={memberNameById}
            membersError={membersError}
            onRetryMembers={() => setMembersNonce((n) => n + 1)}
            serviceTypeSuggestions={serviceTypes}
            onLeadUpdated={handleLeadUpdated}
            onLeadArchivedOrRestored={handleLeadArchivedOrRestored}
            onLeadNotFound={handleLeadNotFound}
            onOpenShareModal={() => {
              setIsDetailsDrawerOpen(false)
              setIsShareModalOpen(true)
            }}
            onOpenTransferModal={() => {
              setIsDetailsDrawerOpen(false)
              setIsTransferModalOpen(true)
            }}
          />
        </DrawerDialog>
      )}

      <AddLeadModal
        open={isAddModalOpen}
        organizationId={organizationId}
        isOrgAdmin={isOrgAdmin}
        currentUserId={currentUserId}
        members={members}
        membersError={membersError}
        onRetryMembers={() => setMembersNonce((n) => n + 1)}
        serviceTypeSuggestions={serviceTypes}
        onClose={() => setIsAddModalOpen(false)}
        onCreated={handleLeadCreated}
      />

      <ShareAccessModal
        open={isShareModalOpen}
        organizationId={organizationId}
        lead={selectedLead}
        members={members}
        membersError={membersError}
        onRetryMembers={() => setMembersNonce((n) => n + 1)}
        onLeadNotFound={handleLeadNotFound}
        onClose={() => setIsShareModalOpen(false)}
      />

      <TransferOwnerModal
        open={isTransferModalOpen}
        organizationId={organizationId}
        lead={selectedLead}
        currentOwnerName={selectedOwnerName}
        members={members}
        membersError={membersError}
        onRetryMembers={() => setMembersNonce((n) => n + 1)}
        onLeadNotFound={handleLeadNotFound}
        onClose={() => setIsTransferModalOpen(false)}
        onTransferred={handleOwnershipTransferred}
      />

      <TemplateManagerModal
        open={isTemplateManagerOpen}
        onClose={() => setIsTemplateManagerOpen(false)}
        onOpenBulkEmail={(templateId) => {
          setIsTemplateManagerOpen(false)
          setBulkInitialTemplateId(templateId)
          setIsBulkMessagingOpen(true)
        }}
      />

      <BulkMessagingModal
        open={isBulkMessagingOpen}
        initialTemplateId={bulkInitialTemplateId}
        onClose={() => setIsBulkMessagingOpen(false)}
      />
        </>
      )}
    </div>
  )
}
