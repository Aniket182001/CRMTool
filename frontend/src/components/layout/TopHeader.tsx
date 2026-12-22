import { useEffect, useRef, useState } from 'react'
import trackEdgeLogo from '../../assets/trackedge-logo.png'
import { useAuth } from '../../context/auth-context'
import { useTheme } from '../../context/theme-context'
import type { UniversalLeadSearchItem } from '../../types/lead'
import {
  CheckIcon,
  ChevronRightIcon,
  ClockAlertIcon,
  LogOutIcon,
  MenuIcon,
  PaletteIcon,
  PlusIcon,
  SendIcon,
  TemplateIcon,
  TransferIcon,
  UsersIcon,
} from '../common/Icons'
import { UniversalSearchBar } from './UniversalSearchBar'

interface TopHeaderProps {
  overdueCount?: number
  onSelectOverdue?: () => void
  onOpenAddLead?: () => void
  onSelectUniversalLead?: (item: UniversalLeadSearchItem) => void
  onOpenAdminManagement?: () => void
  isAdminPageActive?: boolean
  onOpenTemplates?: () => void
  onOpenBulkMessaging?: () => void
  showRailToggle?: boolean
  isRailCollapsed?: boolean
  onToggleRail?: () => void
}

function getUserInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return 'U'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
}

export function TopHeader({
  overdueCount,
  onSelectOverdue,
  onOpenAddLead,
  onSelectUniversalLead,
  onOpenAdminManagement,
  isAdminPageActive = false,
  onOpenTemplates,
  onOpenBulkMessaging,
  showRailToggle = false,
  isRailCollapsed = false,
  onToggleRail,
}: TopHeaderProps) {
  const { user, activeOrg, requestSwitchOrganization, logoutSession } = useAuth()
  const { themeId, activeTheme, themes, setThemeId } = useTheme()
  const [isLoggingOut, setIsLoggingOut] = useState(false)
  const [isMenuOpen, setIsMenuOpen] = useState(false)
  const [isThemeListOpen, setIsThemeListOpen] = useState(false)
  const menuContainerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!isMenuOpen) return

    function handlePointerDown(event: MouseEvent) {
      if (
        menuContainerRef.current &&
        !menuContainerRef.current.contains(event.target as Node)
      ) {
        setIsMenuOpen(false)
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setIsMenuOpen(false)
      }
    }

    document.addEventListener('mousedown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [isMenuOpen])

  if (!user || !activeOrg) return null

  const canSwitchOrg = user.memberships.length > 1
  const hasOverdueCount = typeof overdueCount === 'number'
  const isOverdueUrgent = hasOverdueCount && overdueCount > 0
  const initials = getUserInitials(user.name)

  async function handleLogout() {
    if (isLoggingOut) return
    setIsLoggingOut(true)
    setIsMenuOpen(false)
    await logoutSession()
  }

  return (
    <header
      className="te-header min-h-[56px] w-full bg-white border-b border-[#E5E7EB] px-3 sm:px-5 py-2 sm:py-0 flex flex-wrap sm:flex-nowrap items-center justify-between gap-2.5 sm:gap-4 shrink-0"
    >
      <div className="flex items-center gap-2 sm:gap-3 min-w-0">
        {showRailToggle && onToggleRail && (
          <button
            type="button"
            onClick={onToggleRail}
            aria-expanded={!isRailCollapsed}
            aria-label={isRailCollapsed ? 'Show status navigation' : 'Hide status navigation'}
            title={isRailCollapsed ? 'Show status rail' : 'Collapse status rail'}
            className="te-btn te-header-control rounded-lg border border-[#E5E7EB] bg-white p-1.5 text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] hover:border-[#D1D5DB] transition-colors cursor-pointer"
          >
            <MenuIcon className="h-4 w-4" />
          </button>
        )}

        <img
          src={trackEdgeLogo}
          alt="TrackEdge CRM"
          className="te-header-logo h-6 sm:h-7 w-auto object-contain shrink-0"
        />
        <span className="te-header-divider h-4 w-px bg-[#E5E7EB] hidden sm:inline-block" aria-hidden="true" />
        <div className="flex items-center gap-1.5 sm:gap-2 min-w-0">
          <span
            className="te-header-org text-[13px] sm:text-[14px] font-semibold tracking-[-0.01em] truncate max-w-[115px] sm:max-w-[200px] text-[#111827]"
          >
            {activeOrg.organization_name}
          </span>
          <span
            className={`te-header-role shrink-0 rounded-md border px-1.5 sm:px-2 py-0.5 text-[10.5px] sm:text-[11px] font-semibold tracking-wide ${
              activeOrg.role === 'ADMIN'
                ? 'bg-[#EFF6FF] text-[#0A66FF] border-[#BFDBFE]'
                : 'bg-[#F8FAFC] text-[#4B5563] border-[#E5E7EB]'
            }`}
          >
            {activeOrg.role}
          </span>
          {canSwitchOrg && (
            <button
              type="button"
              onClick={requestSwitchOrganization}
              title="Switch organization"
              className="te-btn te-header-control inline-flex items-center gap-1.5 rounded-lg border border-[#E5E7EB] bg-white px-2 sm:px-2.5 py-1 text-[11.5px] sm:text-[12px] font-medium text-[#111827] transition-colors hover:bg-[#F8FAFC] hover:border-[#BFDBFE] cursor-pointer shrink-0"
            >
              <TransferIcon className="h-3.5 w-3.5 text-[#0A66FF] shrink-0" />
              <span className="sm:hidden">Switch</span>
              <span className="hidden sm:inline">Switch org</span>
            </button>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2 sm:gap-3 shrink-0 ml-auto">
        <UniversalSearchBar
          organizationId={activeOrg.organization_id}
          onSelectAccessibleLead={onSelectUniversalLead}
        />

        {hasOverdueCount && onSelectOverdue && (
          <button
            type="button"
            onClick={onSelectOverdue}
            title="View overdue follow-ups"
            className={`te-btn te-header-overdue inline-flex items-center gap-1.5 rounded-lg border px-2.5 sm:px-3 py-1.5 text-[12px] font-medium transition-colors cursor-pointer ${
              isOverdueUrgent
                ? 'te-header-overdue-urgent bg-[#FEF2F2] border-[#FECACA] text-[#B91C1C] hover:bg-[#FEE2E2]'
                : 'te-header-control bg-white border-[#E5E7EB] text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827]'
            }`}
          >
            <ClockAlertIcon className="h-3.5 w-3.5 shrink-0" />
            <span className="tabular-nums font-semibold">{overdueCount}</span>
            <span className="hidden md:inline">overdue</span>
          </button>
        )}

        {onOpenAddLead && (
          <button
            type="button"
            onClick={onOpenAddLead}
            className="te-btn te-btn-accent inline-flex items-center gap-1.5 rounded-lg px-2.5 sm:px-3.5 py-1.5 text-[12.5px] sm:text-[13px] font-semibold bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] text-white shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 transition-all cursor-pointer"
          >
            <PlusIcon className="h-3.5 w-3.5 shrink-0" />
            <span className="sm:hidden">Lead</span>
            <span className="hidden sm:inline">Add Lead</span>
          </button>
        )}

        <div ref={menuContainerRef} className="relative">
          <button
            type="button"
            onClick={() => setIsMenuOpen((prev) => !prev)}
            aria-label="Open account menu"
            aria-haspopup="menu"
            aria-expanded={isMenuOpen}
            title={`${user.name} (${user.email})`}
            className={`te-btn te-avatar-ring w-9 h-9 rounded-full p-[2px] bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] transition-all cursor-pointer ${
              isMenuOpen
                ? 'shadow-[0_0_16px_rgba(31,162,255,0.62),0_2px_8px_rgba(10,102,255,0.32)]'
                : 'shadow-[0_0_12px_rgba(31,162,255,0.42),0_2px_6px_rgba(10,102,255,0.22)] hover:shadow-[0_0_16px_rgba(31,162,255,0.58),0_3px_8px_rgba(10,102,255,0.3)]'
            }`}
          >
            <span
              className={`te-avatar-inner w-full h-full rounded-full flex items-center justify-center text-[12px] font-semibold tracking-tight text-[#111827] transition-colors ${
                isMenuOpen ? 'bg-[#F8FAFC]' : 'bg-white hover:bg-[#F8FAFC]'
              }`}
            >
              {initials}
            </span>
          </button>

          {isMenuOpen && (
            <div
              role="menu"
              aria-label="Account menu"
              className="te-menu-surface absolute right-0 mt-2 w-72 rounded-xl border border-[#E5E7EB] bg-white shadow-lg py-1.5 z-50"
            >
              <div className="px-3.5 py-2.5 border-b border-[#EEF1F4] space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[13px] font-semibold truncate text-[#111827]">
                    {user.name}
                  </span>
                  <span
                    data-badge-tone={activeOrg.role === 'ADMIN' ? 'blue' : 'slate'}
                    className={`te-badge shrink-0 rounded-md border px-1.5 py-0.5 text-[10px] font-semibold tracking-wide ${
                      activeOrg.role === 'ADMIN'
                        ? 'bg-[#EFF6FF] text-[#0A66FF] border-[#BFDBFE]'
                        : 'bg-[#F8FAFC] text-[#4B5563] border-[#E5E7EB]'
                    }`}
                  >
                    {activeOrg.role}
                  </span>
                </div>
                <p className="text-[11.5px] truncate text-[#6B7280]">
                  {user.email}
                </p>
              </div>

              <div className="py-1">
                {activeOrg.role === 'ADMIN' && onOpenAdminManagement && (
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setIsMenuOpen(false)
                      onOpenAdminManagement()
                    }}
                    className={`te-btn w-full px-3.5 py-2 text-left text-[12.5px] font-medium flex items-center justify-between gap-2 text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer ${
                      isAdminPageActive ? 'bg-[#EFF6FF]' : ''
                    }`}
                  >
                    <span className="flex items-center gap-2.5">
                      <UsersIcon className="h-4 w-4 text-[#0A66FF] shrink-0" />
                      <span>Admin Management</span>
                    </span>
                    {isAdminPageActive && (
                      <CheckIcon className="h-3.5 w-3.5 text-[#0A66FF] shrink-0" />
                    )}
                  </button>
                )}

                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setIsMenuOpen(false)
                    onOpenTemplates?.()
                  }}
                  className="te-btn w-full px-3.5 py-2 text-left text-[12.5px] font-medium flex items-center gap-2.5 text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer"
                >
                  <TemplateIcon className="h-4 w-4 text-[#4B5563] shrink-0" />
                  <span>Templates</span>
                </button>

                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setIsMenuOpen(false)
                    onOpenBulkMessaging?.()
                  }}
                  className="te-btn w-full px-3.5 py-2 text-left text-[12.5px] font-medium flex items-center gap-2.5 text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer"
                >
                  <SendIcon className="h-4 w-4 text-[#4B5563] shrink-0" />
                  <span>Bulk Messaging</span>
                </button>

                <button
                  type="button"
                  aria-expanded={isThemeListOpen}
                  aria-controls="te-theme-picker-group"
                  onClick={() => setIsThemeListOpen((prev) => !prev)}
                  className="te-btn w-full px-3.5 py-2 text-left text-[12.5px] font-medium flex items-center justify-between gap-2 text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer"
                >
                  <span className="flex items-center gap-2.5 min-w-0">
                    <PaletteIcon className="h-4 w-4 text-[#4B5563] shrink-0" />
                    <span>Theme</span>
                  </span>
                  <span className="flex items-center gap-1.5 shrink-0">
                    <span className="text-[11px] font-medium text-[#6B7280] truncate max-w-[92px]">
                      {activeTheme.name}
                    </span>
                    <ChevronRightIcon
                      className={`h-3.5 w-3.5 text-[#6B7280] transition-transform duration-150 ${
                        isThemeListOpen ? 'rotate-90' : ''
                      }`}
                    />
                  </span>
                </button>

                {isThemeListOpen && (
                  <div
                    id="te-theme-picker-group"
                    role="group"
                    aria-label="Workspace themes"
                    className="mx-2 mb-1 mt-0.5 rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] p-1 space-y-0.5"
                  >
                    {themes.map((theme) => {
                      const isSelected = theme.id === themeId
                      return (
                        <button
                          key={theme.id}
                          type="button"
                          role="menuitemradio"
                          aria-checked={isSelected}
                          onClick={() => setThemeId(theme.id)}
                          className={`te-btn w-full rounded-md px-2.5 py-1.5 text-left flex items-center justify-between gap-2 transition-colors cursor-pointer ${
                            isSelected
                              ? 'te-theme-option-active bg-white shadow-xs text-[#111827] ring-1 ring-[#BFDBFE]'
                              : 'text-[#1F2937] hover:bg-white/75'
                          }`}
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            <span
                              className="inline-flex items-center shrink-0 rounded-full border border-black/15 p-[1px] bg-white"
                              aria-hidden="true"
                            >
                              {theme.swatches.map((hex, idx) => (
                                <span
                                  key={`${theme.id}-swatch-${idx}`}
                                  className="h-2.5 w-2.5 rounded-full -ml-0.5 first:ml-0 border border-black/10"
                                  style={{ backgroundColor: hex }}
                                />
                              ))}
                            </span>
                            <div className="min-w-0">
                              <div className="text-[12px] font-semibold leading-tight truncate">
                                {theme.name}
                              </div>
                              <div className="text-[10.5px] leading-tight text-[#6B7280] truncate">
                                {theme.subtitle}
                              </div>
                            </div>
                          </div>
                          {isSelected && (
                            <CheckIcon className="h-3.5 w-3.5 shrink-0 text-[#0A66FF]" />
                          )}
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>

              <div className="border-t border-[#EEF1F4] pt-1 mt-0.5">
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => void handleLogout()}
                  disabled={isLoggingOut}
                  className="te-btn w-full px-3.5 py-2 text-left text-[12.5px] font-medium flex items-center gap-2.5 text-[#B91C1C] hover:bg-[#FEF2F2] disabled:opacity-60 cursor-pointer"
                >
                  <LogOutIcon className="h-4 w-4 shrink-0" />
                  <span>{isLoggingOut ? 'Signing out...' : 'Sign out'}</span>
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  )
}
