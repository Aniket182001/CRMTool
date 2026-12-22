import { type FormEvent, useEffect, useMemo, useState } from 'react'
import {
  createOrganizationUser,
  deleteOrganizationUser,
  listOrganizationUsersAdmin,
  updateOrganizationUser,
} from '../../api/auth'
import type {
  MembershipStatus,
  OrganizationAdminUserItem,
  OrgRole,
  UpdateOrgUserPayload,
} from '../../types/auth'
import { formatDisplayDateTime } from '../../utils/datetime'
import { getErrorMessage } from '../../utils/errors'
import {
  ChevronLeftIcon,
  EditIcon,
  EyeIcon,
  EyeOffIcon,
  PlusIcon,
  RefreshIcon,
  SearchIcon,
  TrashIcon,
  UsersIcon,
} from '../common/Icons'

interface AdminManagementPageProps {
  organizationId: string
  organizationName: string
  currentUserId: string
  onBackToWorkspace: () => void
  onUsersChanged: () => void
}

type RoleFilter = 'ALL' | 'ADMIN' | 'MEMBER'
type PanelMode = 'detail' | 'create' | 'edit'

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return 'U'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
}

export function AdminManagementPage({
  organizationId,
  organizationName,
  currentUserId,
  onBackToWorkspace,
  onUsersChanged,
}: AdminManagementPageProps) {
  const [reloadNonce, setReloadNonce] = useState(0)
  const queryKey = `${organizationId}:${reloadNonce}`
  const [usersState, setUsersState] = useState<{
    key: string
    items: OrganizationAdminUserItem[]
    error: string | null
  }>({
    key: '',
    items: [],
    error: null,
  })

  const [searchQuery, setSearchQuery] = useState('')
  const [roleFilter, setRoleFilter] = useState<RoleFilter>('ALL')
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null)
  const [panelMode, setPanelMode] = useState<PanelMode>('detail')
  const [mobileShowRightPane, setMobileShowRightPane] = useState(false)

  // Separate Create / Edit form state
  const [nameDraft, setNameDraft] = useState('')
  const [emailDraft, setEmailDraft] = useState('')
  const [passwordDraft, setPasswordDraft] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [roleDraft, setRoleDraft] = useState<OrgRole>('MEMBER')
  const [statusDraft, setStatusDraft] = useState<MembershipStatus>('ACTIVE')
  const [isSaving, setIsSaving] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const [actionNotice, setActionNotice] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  // Delete confirmation state (inline inside User Detail view)
  const [isConfirmingDelete, setIsConfirmingDelete] = useState(false)
  const [transferToUserId, setTransferToUserId] = useState('')
  const [isDeleting, setIsDeleting] = useState(false)

  const users = usersState.items
  const isLoading = usersState.key !== queryKey
  const loadError = usersState.key === queryKey ? usersState.error : null

  useEffect(() => {
    const controller = new AbortController()

    listOrganizationUsersAdmin(organizationId, controller.signal)
      .then((items) => {
        if (controller.signal.aborted) return
        setUsersState({ key: queryKey, items, error: null })
      })
      .catch((err) => {
        if (controller.signal.aborted) return
        setUsersState((prev) => ({
          key: queryKey,
          items: prev.items,
          error: getErrorMessage(err, 'Unable to load organization users.'),
        }))
      })

    return () => controller.abort()
  }, [organizationId, queryKey])

  function setUsers(updater: (prev: OrganizationAdminUserItem[]) => OrganizationAdminUserItem[]) {
    setUsersState((prev) => ({
      ...prev,
      items: updater(prev.items),
    }))
  }

  const filteredUsers = useMemo(() => {
    const needle = searchQuery.trim().toLowerCase()
    return users.filter((u) => {
      if (roleFilter !== 'ALL' && u.role !== roleFilter) return false
      if (!needle) return true
      return (
        u.name.toLowerCase().includes(needle) ||
        u.email.toLowerCase().includes(needle) ||
        u.role.toLowerCase().includes(needle)
      )
    })
  }, [users, searchQuery, roleFilter])

  const effectiveSelectedUser = useMemo(() => {
    if (selectedUserId) {
      const exact = users.find((u) => u.user_id === selectedUserId)
      if (exact) return exact
    }
    return filteredUsers[0] ?? users[0] ?? null
  }, [users, filteredUsers, selectedUserId])

  const counts = useMemo(() => {
    let admins = 0
    let members = 0
    let suspended = 0
    for (const u of users) {
      if (u.role === 'ADMIN') admins += 1
      else members += 1
      if (u.membership_status === 'SUSPENDED' || !u.is_active) suspended += 1
    }
    return { total: users.length, admins, members, suspended }
  }, [users])

  const replacementCandidates = useMemo(() => {
    if (!effectiveSelectedUser) return []
    const activeOthers = users.filter(
      (u) =>
        u.user_id !== effectiveSelectedUser.user_id &&
        u.membership_status === 'ACTIVE' &&
        u.is_active,
    )
    activeOthers.sort((a, b) => {
      if (a.user_id === currentUserId) return -1
      if (b.user_id === currentUserId) return 1
      return a.name.localeCompare(b.name)
    })
    return activeOthers
  }, [users, effectiveSelectedUser, currentUserId])

  function handleSelectUser(userItem: OrganizationAdminUserItem) {
    setSelectedUserId(userItem.user_id)
    setPanelMode('detail')
    setMobileShowRightPane(true)
    setIsConfirmingDelete(false)
    setFormError(null)
    setActionError(null)
  }

  function openCreateView() {
    setPanelMode('create')
    setMobileShowRightPane(true)
    setIsConfirmingDelete(false)
    setFormError(null)
    setActionError(null)
    setActionNotice(null)
    setNameDraft('')
    setEmailDraft('')
    setPasswordDraft('')
    setShowPassword(false)
    setRoleDraft('MEMBER')
    setStatusDraft('ACTIVE')
  }

  function openEditView(target: OrganizationAdminUserItem) {
    setSelectedUserId(target.user_id)
    setPanelMode('edit')
    setMobileShowRightPane(true)
    setIsConfirmingDelete(false)
    setFormError(null)
    setActionError(null)
    setActionNotice(null)
    setNameDraft(target.name)
    setEmailDraft(target.email)
    setPasswordDraft('')
    setShowPassword(false)
    setRoleDraft(target.role)
    setStatusDraft(target.membership_status)
  }

  function openDeletePrompt(target: OrganizationAdminUserItem) {
    setIsConfirmingDelete(true)
    setActionError(null)
    setActionNotice(null)
    const fallbackOwner =
      users.find(
        (u) =>
          u.user_id !== target.user_id &&
          u.membership_status === 'ACTIVE' &&
          u.is_active &&
          u.user_id === currentUserId,
      ) ??
      users.find(
        (u) =>
          u.user_id !== target.user_id &&
          u.membership_status === 'ACTIVE' &&
          u.is_active,
      )
    setTransferToUserId(fallbackOwner?.user_id ?? '')
  }

  async function handleCreateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSaving) return
    setFormError(null)
    setActionError(null)
    setActionNotice(null)

    const trimmedName = nameDraft.trim()
    const trimmedEmail = emailDraft.trim().toLowerCase()
    if (!trimmedName) {
      setFormError('Full name is required.')
      return
    }
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setFormError('Please enter a valid email address.')
      return
    }
    if (passwordDraft.length < 8 || passwordDraft.length > 128) {
      setFormError('Password must be between 8 and 128 characters.')
      return
    }

    setIsSaving(true)
    try {
      const created = await createOrganizationUser(organizationId, {
        name: trimmedName,
        email: trimmedEmail,
        password: passwordDraft,
        role: roleDraft,
      })
      setUsers((prev) => [...prev, created].sort((a, b) => a.name.localeCompare(b.name)))
      setSelectedUserId(created.user_id)
      setPanelMode('detail')
      setPasswordDraft('')
      setShowPassword(false)
      setActionNotice(`Created user ${created.name} (${created.email}) as ${created.role}.`)
      onUsersChanged()
    } catch (err) {
      setFormError(getErrorMessage(err, 'Unable to create user.'))
    } finally {
      setIsSaving(false)
    }
  }

  async function handleEditSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSaving || !effectiveSelectedUser) return
    setFormError(null)
    setActionError(null)
    setActionNotice(null)

    const target = effectiveSelectedUser
    const trimmedName = nameDraft.trim()
    const trimmedEmail = emailDraft.trim().toLowerCase()
    const payload: UpdateOrgUserPayload = {}

    if (!target.has_other_organizations) {
      if (!trimmedName) {
        setFormError('Full name is required.')
        return
      }
      if (!trimmedEmail || !trimmedEmail.includes('@')) {
        setFormError('Please enter a valid email address.')
        return
      }
      if (trimmedName !== target.name) payload.name = trimmedName
      if (trimmedEmail !== target.email.toLowerCase()) payload.email = trimmedEmail
      if (passwordDraft.length > 0) {
        if (passwordDraft.length < 8 || passwordDraft.length > 128) {
          setFormError('New password must be between 8 and 128 characters.')
          return
        }
        payload.password = passwordDraft
      }
    }

    if (roleDraft !== target.role) payload.role = roleDraft
    if (statusDraft !== target.membership_status) payload.membership_status = statusDraft

    if (Object.keys(payload).length === 0) {
      setFormError('No changes detected to save.')
      return
    }

    setIsSaving(true)
    try {
      const updated = await updateOrganizationUser(organizationId, target.user_id, payload)
      setUsers((prev) =>
        prev
          .map((item) => (item.user_id === updated.user_id ? updated : item))
          .sort((a, b) => a.name.localeCompare(b.name)),
      )
      setSelectedUserId(updated.user_id)
      setPanelMode('detail')
      setPasswordDraft('')
      setShowPassword(false)
      setActionNotice(
        payload.password
          ? `Saved changes for ${updated.name} and reset their password.`
          : `Saved changes for ${updated.name}.`,
      )
      onUsersChanged()
    } catch (err) {
      setFormError(getErrorMessage(err, 'Unable to update user.'))
    } finally {
      setIsSaving(false)
    }
  }

  async function handleConfirmDelete() {
    if (!effectiveSelectedUser || isDeleting) return
    setActionError(null)
    setActionNotice(null)

    const target = effectiveSelectedUser
    const needsTransfer = target.owned_leads_count > 0
    if (needsTransfer && !transferToUserId) {
      setActionError('Select an active member to receive this user’s owned leads.')
      return
    }

    setIsDeleting(true)
    try {
      const res = await deleteOrganizationUser(
        organizationId,
        target.user_id,
        needsTransfer ? transferToUserId : undefined,
      )
      const remaining = users.filter((u) => u.user_id !== target.user_id)
      setUsers(() => remaining)
      setSelectedUserId(remaining[0]?.user_id ?? null)
      setIsConfirmingDelete(false)
      setMobileShowRightPane(false)
      const transferMsg =
        res.reassigned_leads_count > 0
          ? ` Reassigned ${res.reassigned_leads_count} lead(s).`
          : ''
      setActionNotice(
        res.action === 'deleted_user'
          ? `Deleted ${target.name} (${target.email}).${transferMsg}`
          : `Removed ${target.name} from ${organizationName}.${transferMsg}`,
      )
      onUsersChanged()
    } catch (err) {
      setActionError(getErrorMessage(err, 'Unable to delete user.'))
    } finally {
      setIsDeleting(false)
    }
  }

  const isSelectedSelf = effectiveSelectedUser?.user_id === currentUserId
  const isSelectedActive =
    effectiveSelectedUser !== null &&
    effectiveSelectedUser.membership_status === 'ACTIVE' &&
    effectiveSelectedUser.is_active

  return (
    <div className="te-workspace-body flex-1 min-h-0 flex flex-col">
      <div className="te-pane flex-1 min-h-0 flex flex-col bg-white border-t-0">
        {/* Dedicated Page Header */}
        <div className="te-pane-header px-4 sm:px-6 py-3.5 border-b border-[#E5E7EB] bg-white flex flex-wrap items-center justify-between gap-3 shrink-0">
          <div className="flex flex-wrap items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={onBackToWorkspace}
              className="te-btn inline-flex items-center gap-1.5 rounded-lg border border-[#E5E7EB] bg-white px-3 py-1.5 text-[12.5px] font-semibold text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer shrink-0"
            >
              <ChevronLeftIcon className="h-4 w-4 text-[#4B5563]" />
              Back to CRM
            </button>

            <span className="h-5 w-px bg-[#E5E7EB] hidden sm:inline-block" aria-hidden="true" />

            <div className="flex items-center gap-2.5 min-w-0">
              <span
                className="te-badge inline-flex h-8 w-8 items-center justify-center rounded-lg border shrink-0"
                data-badge-tone="blue"
                style={{
                  color: '#0A66FF',
                  backgroundColor: '#EFF6FF',
                  borderColor: '#BFDBFE',
                }}
              >
                <UsersIcon className="h-4 w-4" />
              </span>
              <div className="min-w-0">
                <h1 className="text-[16px] font-semibold tracking-[-0.015em] text-[#111827] truncate">
                  Admin Management
                </h1>
                <p className="text-[12px] text-[#6B7280] truncate">
                  Team accounts, roles, and password controls for {organizationName}
                </p>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <div className="hidden lg:flex items-center gap-1.5 mr-1">
              <span className="rounded-md border border-[#E5E7EB] bg-[#F8FAFC] px-2 py-1 text-[11.5px] font-medium text-[#111827] tabular-nums">
                Total: <strong>{counts.total}</strong>
              </span>
              <span
                className="te-badge rounded-md border px-2 py-1 text-[11.5px] font-medium tabular-nums"
                data-badge-tone="violet"
                style={{ color: '#6D28D9', backgroundColor: '#F5F3FF', borderColor: '#DDD6FE' }}
              >
                Admins: <strong>{counts.admins}</strong>
              </span>
              <span
                className="te-badge rounded-md border px-2 py-1 text-[11.5px] font-medium tabular-nums"
                data-badge-tone="emerald"
                style={{ color: '#047857', backgroundColor: '#ECFDF5', borderColor: '#A7F3D0' }}
              >
                Members: <strong>{counts.members}</strong>
              </span>
              {counts.suspended > 0 && (
                <span
                  className="te-badge rounded-md border px-2 py-1 text-[11.5px] font-medium tabular-nums"
                  data-badge-tone="amber"
                  style={{ color: '#B45309', backgroundColor: '#FFFBEB', borderColor: '#FDE68A' }}
                >
                  Suspended: <strong>{counts.suspended}</strong>
                </span>
              )}
            </div>

            <button
              type="button"
              onClick={openCreateView}
              className="te-btn te-btn-accent inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-[12.5px] font-semibold bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] text-white shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 transition-all cursor-pointer"
            >
              <PlusIcon className="h-3.5 w-3.5" />
              Add New User
            </button>

            <button
              type="button"
              onClick={() => setReloadNonce((n) => n + 1)}
              title="Refresh user directory"
              aria-label="Refresh user directory"
              className="te-btn rounded-lg border border-[#E5E7EB] bg-white p-1.5 text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] transition-colors cursor-pointer"
            >
              <RefreshIcon className={`h-4 w-4 ${isLoading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {/* Dedicated Master-Detail Workspace */}
        <div className="flex-1 min-h-0 flex">
          {/* Left Directory Pane */}
          <aside
            aria-label="Organization User Directory"
            className={`${
              mobileShowRightPane ? 'hidden md:flex' : 'flex'
            } w-full md:w-[320px] lg:w-[356px] shrink-0 border-r border-[#E5E7EB] flex-col min-h-0 te-pane-scroll bg-[#F6F7F8]`}
          >
            <div className="te-pane-header p-3.5 border-b border-[#E5E7EB] bg-white space-y-2.5 shrink-0">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[#4B5563]">
                  User Directory ({filteredUsers.length})
                </span>
              </div>

              <search>
                <div className="relative">
                  <SearchIcon className="h-3.5 w-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-[#6B7280] pointer-events-none" />
                  <input
                    type="search"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search name or email..."
                    aria-label="Search organization users"
                    className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white pl-8 pr-2.5 py-1.5 text-[12.5px] text-[#111827]"
                  />
                </div>
              </search>

              <div
                role="group"
                aria-label="Filter users by role"
                className="grid grid-cols-3 rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] p-0.5 gap-0.5"
              >
                {(['ALL', 'ADMIN', 'MEMBER'] as const).map((roleOption) => {
                  const active = roleFilter === roleOption
                  const label =
                    roleOption === 'ALL'
                      ? `All (${counts.total})`
                      : roleOption === 'ADMIN'
                        ? `Admins (${counts.admins})`
                        : `Users (${counts.members})`
                  return (
                    <button
                      key={roleOption}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setRoleFilter(roleOption)}
                      className={`te-btn rounded-md py-1 text-[11.5px] font-semibold transition-all cursor-pointer ${
                        active
                          ? 'te-tab-active bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] text-white shadow-xs'
                          : 'text-[#4B5563] hover:text-[#111827]'
                      }`}
                    >
                      {label}
                    </button>
                  )
                })}
              </div>
            </div>

            <div className="flex-1 overflow-y-auto te-scroll-pane p-2.5 space-y-2">
              {isLoading && users.length === 0 ? (
                <div className="space-y-2 animate-pulse" aria-busy="true">
                  {Array.from({ length: 4 }).map((_, idx) => (
                    <div
                      key={idx}
                      className="rounded-xl border border-[#E5E7EB] bg-white p-3.5 space-y-2"
                    >
                      <div className="h-3.5 w-1/2 rounded bg-[#EEF1F4]" />
                      <div className="h-3 w-3/4 rounded bg-[#EEF1F4]" />
                    </div>
                  ))}
                </div>
              ) : filteredUsers.length === 0 ? (
                <div className="p-6 text-center text-[13px] text-[#6B7280]">
                  {searchQuery.trim() || roleFilter !== 'ALL'
                    ? 'No users match the active search or role filter.'
                    : 'No users found in this organization.'}
                </div>
              ) : (
                filteredUsers.map((item) => {
                  const isSelected =
                    panelMode !== 'create' && effectiveSelectedUser?.user_id === item.user_id
                  const isSelf = item.user_id === currentUserId
                  const isActive = item.membership_status === 'ACTIVE' && item.is_active

                  return (
                    <button
                      key={item.user_id}
                      type="button"
                      onClick={() => handleSelectUser(item)}
                      aria-current={isSelected ? 'true' : undefined}
                      className={`te-btn te-lead-card group relative w-full text-left rounded-xl border bg-white p-3 transition-all cursor-pointer overflow-hidden ${
                        isSelected
                          ? 'te-lead-card-selected border-[#0A66FF] shadow-[0_2px_8px_rgba(10,102,255,0.12)] ring-1 ring-[#BFDBFE]'
                          : 'border-[#E5E7EB] hover:border-[#BFDBFE] hover:shadow-[0_1px_3px_rgba(17,24,39,0.05)]'
                      }`}
                    >
                      {isSelected && (
                        <span
                          className="te-selected-accent-bar absolute left-0 top-2.5 bottom-2.5 w-[3.5px] rounded-r bg-[linear-gradient(180deg,#1FA2FF_0%,#0A66FF_100%)]"
                          aria-hidden="true"
                        />
                      )}

                      <div className="flex items-start gap-2.5">
                        <span
                          className="te-badge h-9 w-9 rounded-full border flex items-center justify-center text-[12px] font-semibold shrink-0"
                          data-badge-tone={item.role === 'ADMIN' ? 'violet' : 'blue'}
                          style={
                            item.role === 'ADMIN'
                              ? {
                                  color: '#6D28D9',
                                  backgroundColor: '#F5F3FF',
                                  borderColor: '#DDD6FE',
                                }
                              : {
                                  color: '#0A66FF',
                                  backgroundColor: '#EFF6FF',
                                  borderColor: '#BFDBFE',
                                }
                          }
                        >
                          {getInitials(item.name)}
                        </span>

                        <div className="min-w-0 flex-1">
                          <div className="flex items-center justify-between gap-1.5">
                            <span className="text-[13px] font-semibold text-[#111827] truncate">
                              {item.name}
                            </span>
                            <span
                              className="te-badge shrink-0 rounded-full border px-1.5 py-0.5 text-[10px] font-semibold"
                              data-badge-tone={item.role === 'ADMIN' ? 'violet' : 'slate'}
                              style={
                                item.role === 'ADMIN'
                                  ? {
                                      color: '#6D28D9',
                                      backgroundColor: '#F5F3FF',
                                      borderColor: '#DDD6FE',
                                    }
                                  : {
                                      color: '#4B5563',
                                      backgroundColor: '#F1F5F9',
                                      borderColor: '#CBD5E1',
                                    }
                              }
                            >
                              {item.role}
                            </span>
                          </div>

                          <div className="text-[12px] text-[#6B7280] truncate mt-0.5">
                            {item.email}
                          </div>

                          <div className="mt-2 flex items-center justify-between gap-2 text-[11px]">
                            <div className="flex items-center gap-1.5">
                              <span
                                className="te-badge rounded-full border px-1.5 py-0.5 font-medium"
                                data-badge-tone={isActive ? 'emerald' : 'amber'}
                                style={
                                  isActive
                                    ? {
                                        color: '#047857',
                                        backgroundColor: '#ECFDF5',
                                        borderColor: '#A7F3D0',
                                      }
                                    : {
                                        color: '#B45309',
                                        backgroundColor: '#FFFBEB',
                                        borderColor: '#FDE68A',
                                      }
                                }
                              >
                                {isActive
                                  ? 'Active'
                                  : item.membership_status === 'SUSPENDED'
                                    ? 'Suspended'
                                    : 'Inactive'}
                              </span>
                              {isSelf && (
                                <span
                                  className="te-badge rounded-full border px-1.5 py-0.5 font-semibold"
                                  data-badge-tone="blue"
                                  style={{
                                    color: '#0A66FF',
                                    backgroundColor: '#EFF6FF',
                                    borderColor: '#BFDBFE',
                                  }}
                                >
                                  You
                                </span>
                              )}
                            </div>
                            <span className="text-[#6B7280] tabular-nums">
                              {item.owned_leads_count} lead{item.owned_leads_count === 1 ? '' : 's'}
                            </span>
                          </div>
                        </div>
                      </div>
                    </button>
                  )
                })
              )}
            </div>
          </aside>

          {/* Right Dedicated Subview Area */}
          <main
            aria-label="User Management Workspace"
            className={`${
              mobileShowRightPane ? 'flex' : 'hidden md:flex'
            } flex-1 min-w-0 flex-col min-h-0 te-pane-scroll bg-[#F6F7F8] overflow-y-auto te-scroll-pane`}
          >
            <div className="p-4 sm:p-6 lg:p-8 max-w-[840px] w-full mx-auto space-y-5">
              {/* Mobile back to directory button */}
              <div className="md:hidden">
                <button
                  type="button"
                  onClick={() => setMobileShowRightPane(false)}
                  className="te-btn inline-flex items-center gap-1.5 rounded-lg border border-[#E5E7EB] bg-white px-3 py-1.5 text-[12px] font-semibold text-[#111827] cursor-pointer"
                >
                  <ChevronLeftIcon className="h-3.5 w-3.5" />
                  All Users
                </button>
              </div>

              {loadError && (
                <div className="flex items-center justify-between gap-2 rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[13px] text-[#B91C1C]">
                  <span>{loadError}</span>
                  <button
                    type="button"
                    onClick={() => setReloadNonce((n) => n + 1)}
                    className="font-semibold underline cursor-pointer"
                  >
                    Retry
                  </button>
                </div>
              )}

              {actionNotice && (
                <div
                  role="status"
                  aria-live="polite"
                  className="rounded-xl border border-[#BBF7D0] bg-[#ECFDF3] px-4 py-3 text-[13px] font-medium text-[#166534]"
                >
                  {actionNotice}
                </div>
              )}

              {actionError && (
                <div
                  role="status"
                  aria-live="polite"
                  className="rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[13px] font-medium text-[#B91C1C]"
                >
                  {actionError}
                </div>
              )}

              {/* VIEW 1: SEPARATE ADD NEW USER UI */}
              {panelMode === 'create' && (
                <section
                  key="create-user-view"
                  className="te-user-switch-anim space-y-5"
                  aria-labelledby="te-create-user-heading"
                >
                  <div className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-5 sm:p-6 flex flex-wrap items-center justify-between gap-3">
                    <div className="space-y-1">
                      <span
                        className="te-badge inline-flex items-center rounded-full border px-2.5 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide"
                        data-badge-tone="blue"
                        style={{
                          color: '#0A66FF',
                          backgroundColor: '#EFF6FF',
                          borderColor: '#BFDBFE',
                        }}
                      >
                        New User Onboarding
                      </span>
                      <h2
                        id="te-create-user-heading"
                        className="text-[19px] font-semibold text-[#111827]"
                      >
                        Add New User to {organizationName}
                      </h2>
                      <p className="text-[13px] text-[#6B7280]">
                        Create login credentials and choose whether this account has standard member or admin access.
                      </p>
                    </div>

                    <button
                      type="button"
                      onClick={() => {
                        setPanelMode('detail')
                        setFormError(null)
                      }}
                      className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-3 py-1.5 text-[12.5px] font-medium text-[#111827] hover:bg-[#F8FAFC] cursor-pointer"
                    >
                      Cancel
                    </button>
                  </div>

                  <form
                    onSubmit={(e) => void handleCreateSubmit(e)}
                    aria-labelledby="te-create-user-heading"
                    className="space-y-4"
                  >
                    <div className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-5 sm:p-6 space-y-4">
                      <h3 className="text-[12px] font-semibold uppercase tracking-[0.06em] text-[#4B5563] border-b border-[#EEF1F4] pb-2">
                        1. Account Identity &amp; Password
                      </h3>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                          <label
                            htmlFor="te-create-user-name"
                            className="block text-[12px] font-semibold text-[#4B5563] mb-1.5"
                          >
                            Full Name <span aria-hidden="true" className="text-[#DC2626]">*</span>
                          </label>
                          <input
                            id="te-create-user-name"
                            name="name"
                            type="text"
                            autoComplete="name"
                            required
                            disabled={isSaving}
                            value={nameDraft}
                            onChange={(e) => {
                              setNameDraft(e.target.value)
                              if (formError) setFormError(null)
                            }}
                            placeholder="e.g., Shital Sharma"
                            className="te-input w-full h-[40px] rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-3 text-[13.5px] text-[#111827]"
                          />
                        </div>

                        <div>
                          <label
                            htmlFor="te-create-user-email"
                            className="block text-[12px] font-semibold text-[#4B5563] mb-1.5"
                          >
                            Email Address <span aria-hidden="true" className="text-[#DC2626]">*</span>
                          </label>
                          <input
                            id="te-create-user-email"
                            name="email"
                            type="email"
                            autoComplete="email"
                            autoCorrect="off"
                            autoCapitalize="none"
                            spellCheck={false}
                            required
                            disabled={isSaving}
                            value={emailDraft}
                            onChange={(e) => {
                              setEmailDraft(e.target.value)
                              if (formError) setFormError(null)
                            }}
                            placeholder="user@company.com"
                            className="te-input w-full h-[40px] rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-3 text-[13.5px] text-[#111827]"
                          />
                        </div>
                      </div>

                      <div className="max-w-md">
                        <label
                          htmlFor="te-create-user-password"
                          className="block text-[12px] font-semibold text-[#4B5563] mb-1.5"
                        >
                          Initial Password <span aria-hidden="true" className="text-[#DC2626]">*</span>
                        </label>
                        <div className="relative">
                          <input
                            id="te-create-user-password"
                            name="password"
                            type={showPassword ? 'text' : 'password'}
                            autoComplete="new-password"
                            minLength={8}
                            maxLength={128}
                            required
                            disabled={isSaving}
                            value={passwordDraft}
                            onChange={(e) => {
                              setPasswordDraft(e.target.value)
                              if (formError) setFormError(null)
                            }}
                            placeholder="Minimum 8 characters"
                            className="te-input w-full h-[40px] rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white pl-3 pr-10 text-[13.5px] text-[#111827]"
                          />
                          <button
                            type="button"
                            aria-pressed={showPassword}
                            aria-label={showPassword ? 'Hide password' : 'Show password'}
                            disabled={isSaving}
                            onClick={() => setShowPassword((prev) => !prev)}
                            className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1.5 text-[#6B7280] hover:text-[#111827] cursor-pointer"
                          >
                            {showPassword ? (
                              <EyeOffIcon className="h-4 w-4" />
                            ) : (
                              <EyeIcon className="h-4 w-4" />
                            )}
                          </button>
                        </div>
                        <p className="mt-1.5 text-[11.5px] text-[#6B7280]">
                          Must be 8–128 characters. Share this securely with the user for their first sign-in.
                        </p>
                      </div>
                    </div>

                    <fieldset className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-5 sm:p-6 space-y-3">
                      <legend className="text-[12px] font-semibold uppercase tracking-[0.06em] text-[#4B5563]">
                        2. Organization Role
                      </legend>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <label
                          className={`rounded-xl border p-3.5 cursor-pointer transition-all flex items-start gap-3 ${
                            roleDraft === 'MEMBER'
                              ? 'te-lead-card-selected border-[#0A66FF] ring-1 ring-[#BFDBFE]'
                              : 'border-[#E5E7EB] hover:border-[#BFDBFE]'
                          }`}
                        >
                          <input
                            type="radio"
                            name="create_role"
                            value="MEMBER"
                            checked={roleDraft === 'MEMBER'}
                            onChange={() => setRoleDraft('MEMBER')}
                            disabled={isSaving}
                            className="mt-0.5 accent-[#0A66FF]"
                          />
                          <div>
                            <div className="text-[13px] font-semibold text-[#111827]">
                              Normal User (MEMBER)
                            </div>
                            <p className="text-[12px] text-[#6B7280] mt-0.5">
                              Can create leads, manage assigned or shared leads, and use universal search.
                            </p>
                          </div>
                        </label>

                        <label
                          className={`rounded-xl border p-3.5 cursor-pointer transition-all flex items-start gap-3 ${
                            roleDraft === 'ADMIN'
                              ? 'te-lead-card-selected border-[#0A66FF] ring-1 ring-[#BFDBFE]'
                              : 'border-[#E5E7EB] hover:border-[#BFDBFE]'
                          }`}
                        >
                          <input
                            type="radio"
                            name="create_role"
                            value="ADMIN"
                            checked={roleDraft === 'ADMIN'}
                            onChange={() => setRoleDraft('ADMIN')}
                            disabled={isSaving}
                            className="mt-0.5 accent-[#0A66FF]"
                          />
                          <div>
                            <div className="text-[13px] font-semibold text-[#111827]">
                              Organization Admin (ADMIN)
                            </div>
                            <p className="text-[12px] text-[#6B7280] mt-0.5">
                              Full access to all org leads, ownership transfers, and Admin Management.
                            </p>
                          </div>
                        </label>
                      </div>
                    </fieldset>

                    {formError && (
                      <div
                        role="status"
                        aria-live="polite"
                        className="rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[13px] font-medium text-[#B91C1C]"
                      >
                        {formError}
                      </div>
                    )}

                    <div className="flex items-center justify-end gap-2.5">
                      <button
                        type="button"
                        disabled={isSaving}
                        onClick={() => {
                          setPanelMode('detail')
                          setFormError(null)
                        }}
                        className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-4 py-2 text-[13px] font-medium text-[#111827] hover:bg-[#F8FAFC] cursor-pointer"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={isSaving}
                        className="te-btn te-btn-accent rounded-lg px-5 py-2 text-[13px] font-semibold bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] text-white shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-60 cursor-pointer"
                      >
                        {isSaving ? 'Creating User...' : 'Create User Account'}
                      </button>
                    </div>
                  </form>
                </section>
              )}

              {/* VIEW 2: SEPARATE EDIT USER DETAILS & PASSWORD UI */}
              {panelMode === 'edit' && effectiveSelectedUser && (
                <section
                  key={`edit-${effectiveSelectedUser.user_id}`}
                  className="te-user-switch-anim space-y-5"
                  aria-labelledby="te-edit-user-heading"
                >
                  <div className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-5 sm:p-6 flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-3.5 min-w-0">
                      <span
                        className="te-badge h-12 w-12 rounded-full border flex items-center justify-center text-[15px] font-semibold shrink-0"
                        data-badge-tone="amber"
                        style={{
                          color: '#B45309',
                          backgroundColor: '#FFFBEB',
                          borderColor: '#FDE68A',
                        }}
                      >
                        {getInitials(effectiveSelectedUser.name)}
                      </span>
                      <div className="min-w-0">
                        <span
                          className="te-badge inline-flex items-center rounded-full border px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide"
                          data-badge-tone="amber"
                          style={{
                            color: '#B45309',
                            backgroundColor: '#FFFBEB',
                            borderColor: '#FDE68A',
                          }}
                        >
                          Editing User Details
                        </span>
                        <h2
                          id="te-edit-user-heading"
                          className="text-[19px] font-semibold text-[#111827] truncate mt-0.5"
                        >
                          {effectiveSelectedUser.name}
                        </h2>
                        <p className="text-[12.5px] text-[#6B7280] truncate">
                          {effectiveSelectedUser.email}
                        </p>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => {
                        setPanelMode('detail')
                        setFormError(null)
                      }}
                      className="te-btn inline-flex items-center gap-1 rounded-lg border border-[#E5E7EB] bg-white px-3 py-1.5 text-[12.5px] font-medium text-[#111827] hover:bg-[#F8FAFC] cursor-pointer"
                    >
                      <ChevronLeftIcon className="h-3.5 w-3.5" />
                      Back to User Profile
                    </button>
                  </div>

                  {effectiveSelectedUser.has_other_organizations && (
                    <div className="rounded-xl border border-[#FDE68A] bg-[#FFFBEB] px-4 py-3 text-[12.5px] text-[#92400E]">
                      This account belongs to multiple organizations. Name, email, and password cannot be changed from a single organization; role and organization status can still be updated below.
                    </div>
                  )}

                  <form
                    onSubmit={(e) => void handleEditSubmit(e)}
                    aria-labelledby="te-edit-user-heading"
                    className="space-y-4"
                  >
                    <div className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-5 sm:p-6 space-y-4">
                      <h3 className="text-[12px] font-semibold uppercase tracking-[0.06em] text-[#4B5563] border-b border-[#EEF1F4] pb-2">
                        1. Profile Information
                      </h3>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                          <label
                            htmlFor="te-edit-user-name"
                            className="block text-[12px] font-semibold text-[#4B5563] mb-1.5"
                          >
                            Full Name <span aria-hidden="true" className="text-[#DC2626]">*</span>
                          </label>
                          <input
                            id="te-edit-user-name"
                            name="name"
                            type="text"
                            autoComplete="name"
                            required
                            disabled={isSaving || effectiveSelectedUser.has_other_organizations}
                            value={nameDraft}
                            onChange={(e) => {
                              setNameDraft(e.target.value)
                              if (formError) setFormError(null)
                            }}
                            className="te-input w-full h-[40px] rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-3 text-[13.5px] text-[#111827] disabled:opacity-60"
                          />
                        </div>

                        <div>
                          <label
                            htmlFor="te-edit-user-email"
                            className="block text-[12px] font-semibold text-[#4B5563] mb-1.5"
                          >
                            Email Address <span aria-hidden="true" className="text-[#DC2626]">*</span>
                          </label>
                          <input
                            id="te-edit-user-email"
                            name="email"
                            type="email"
                            autoComplete="email"
                            autoCorrect="off"
                            autoCapitalize="none"
                            spellCheck={false}
                            required
                            disabled={isSaving || effectiveSelectedUser.has_other_organizations}
                            value={emailDraft}
                            onChange={(e) => {
                              setEmailDraft(e.target.value)
                              if (formError) setFormError(null)
                            }}
                            className="te-input w-full h-[40px] rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-3 text-[13.5px] text-[#111827] disabled:opacity-60"
                          />
                        </div>
                      </div>
                    </div>

                    <div className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-5 sm:p-6 space-y-4">
                      <h3 className="text-[12px] font-semibold uppercase tracking-[0.06em] text-[#4B5563] border-b border-[#EEF1F4] pb-2">
                        2. Organization Role &amp; Access Status
                      </h3>

                      {isSelectedSelf && (
                        <p className="text-[12px] text-[#6B7280]">
                          Your own admin role and active status cannot be downgraded from this screen.
                        </p>
                      )}

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                          <label
                            htmlFor="te-edit-user-role"
                            className="block text-[12px] font-semibold text-[#4B5563] mb-1.5"
                          >
                            Role
                          </label>
                          <select
                            id="te-edit-user-role"
                            name="role"
                            disabled={isSaving || isSelectedSelf}
                            value={roleDraft}
                            onChange={(e) => setRoleDraft(e.target.value as OrgRole)}
                            className="te-input w-full h-[40px] rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-3 text-[13.5px] text-[#111827] disabled:opacity-60"
                          >
                            <option value="MEMBER">Normal User (MEMBER)</option>
                            <option value="ADMIN">Organization Admin (ADMIN)</option>
                          </select>
                        </div>

                        <div>
                          <label
                            htmlFor="te-edit-user-status"
                            className="block text-[12px] font-semibold text-[#4B5563] mb-1.5"
                          >
                            Access Status
                          </label>
                          <select
                            id="te-edit-user-status"
                            name="membership_status"
                            disabled={isSaving || isSelectedSelf}
                            value={statusDraft}
                            onChange={(e) => setStatusDraft(e.target.value as MembershipStatus)}
                            className="te-input w-full h-[40px] rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-3 text-[13.5px] text-[#111827] disabled:opacity-60"
                          >
                            <option value="ACTIVE">Active</option>
                            <option value="SUSPENDED">Suspended</option>
                          </select>
                        </div>
                      </div>
                    </div>

                    <div className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-5 sm:p-6 space-y-3">
                      <h3 className="text-[12px] font-semibold uppercase tracking-[0.06em] text-[#4B5563] border-b border-[#EEF1F4] pb-2">
                        3. Reset Password (Optional)
                      </h3>

                      <div className="max-w-md">
                        <label
                          htmlFor="te-edit-user-password"
                          className="block text-[12px] font-semibold text-[#4B5563] mb-1.5"
                        >
                          New Password
                        </label>
                        <div className="relative">
                          <input
                            id="te-edit-user-password"
                            name="password"
                            type={showPassword ? 'text' : 'password'}
                            autoComplete="new-password"
                            minLength={8}
                            maxLength={128}
                            disabled={isSaving || effectiveSelectedUser.has_other_organizations}
                            value={passwordDraft}
                            onChange={(e) => {
                              setPasswordDraft(e.target.value)
                              if (formError) setFormError(null)
                            }}
                            placeholder="Leave blank to keep existing password"
                            className="te-input w-full h-[40px] rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white pl-3 pr-10 text-[13.5px] text-[#111827] disabled:opacity-60"
                          />
                          <button
                            type="button"
                            aria-pressed={showPassword}
                            aria-label={showPassword ? 'Hide password' : 'Show password'}
                            disabled={isSaving || effectiveSelectedUser.has_other_organizations}
                            onClick={() => setShowPassword((prev) => !prev)}
                            className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1.5 text-[#6B7280] hover:text-[#111827] cursor-pointer disabled:opacity-50"
                          >
                            {showPassword ? (
                              <EyeOffIcon className="h-4 w-4" />
                            ) : (
                              <EyeIcon className="h-4 w-4" />
                            )}
                          </button>
                        </div>
                        <p className="mt-1.5 text-[11.5px] text-[#6B7280]">
                          Enter 8–128 characters to reset password. Any active sessions for this user will be signed out.
                        </p>
                      </div>
                    </div>

                    {formError && (
                      <div
                        role="status"
                        aria-live="polite"
                        className="rounded-xl border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-[13px] font-medium text-[#B91C1C]"
                      >
                        {formError}
                      </div>
                    )}

                    <div className="flex items-center justify-end gap-2.5">
                      <button
                        type="button"
                        disabled={isSaving}
                        onClick={() => {
                          setPanelMode('detail')
                          setFormError(null)
                        }}
                        className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-4 py-2 text-[13px] font-medium text-[#111827] hover:bg-[#F8FAFC] cursor-pointer"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={isSaving}
                        className="te-btn te-btn-dark rounded-lg bg-[#16181D] hover:bg-[#272A33] px-5 py-2 text-[13px] font-semibold text-white disabled:opacity-60 cursor-pointer"
                      >
                        {isSaving ? 'Saving Changes...' : 'Save Changes'}
                      </button>
                    </div>
                  </form>
                </section>
              )}

              {/* VIEW 3: SELECTED USER DETAIL PROFILE (DEFAULT VIEW) */}
              {panelMode === 'detail' && effectiveSelectedUser && (
                <section
                  key={`detail-${effectiveSelectedUser.user_id}`}
                  className="te-user-switch-anim space-y-5"
                  aria-label={`Details for ${effectiveSelectedUser.name}`}
                >
                  {/* Prominent Selected User Banner */}
                  <div className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-5 sm:p-6 flex flex-wrap items-center justify-between gap-4">
                    <div className="flex items-center gap-4 min-w-0">
                      <span
                        className="te-badge h-14 w-14 rounded-full border flex items-center justify-center text-[17px] font-semibold shrink-0"
                        data-badge-tone={
                          effectiveSelectedUser.role === 'ADMIN' ? 'violet' : 'blue'
                        }
                        style={
                          effectiveSelectedUser.role === 'ADMIN'
                            ? {
                                color: '#6D28D9',
                                backgroundColor: '#F5F3FF',
                                borderColor: '#DDD6FE',
                              }
                            : {
                                color: '#0A66FF',
                                backgroundColor: '#EFF6FF',
                                borderColor: '#BFDBFE',
                              }
                        }
                      >
                        {getInitials(effectiveSelectedUser.name)}
                      </span>
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h2 className="text-[20px] font-semibold tracking-[-0.015em] text-[#111827] truncate">
                            {effectiveSelectedUser.name}
                          </h2>
                          {isSelectedSelf && (
                            <span
                              className="te-badge rounded-full border px-2 py-0.5 text-[11px] font-semibold"
                              data-badge-tone="blue"
                              style={{
                                color: '#0A66FF',
                                backgroundColor: '#EFF6FF',
                                borderColor: '#BFDBFE',
                              }}
                            >
                              Your Account
                            </span>
                          )}
                        </div>
                        <p className="text-[13px] text-[#6B7280] truncate">
                          {effectiveSelectedUser.email}
                        </p>
                        <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                          <span
                            className="te-badge rounded-full border px-2.5 py-0.5 text-[11px] font-semibold"
                            data-badge-tone={
                              effectiveSelectedUser.role === 'ADMIN' ? 'violet' : 'slate'
                            }
                            style={
                              effectiveSelectedUser.role === 'ADMIN'
                                ? {
                                    color: '#6D28D9',
                                    backgroundColor: '#F5F3FF',
                                    borderColor: '#DDD6FE',
                                  }
                                : {
                                    color: '#4B5563',
                                    backgroundColor: '#F1F5F9',
                                    borderColor: '#CBD5E1',
                                  }
                            }
                          >
                            {effectiveSelectedUser.role}
                          </span>
                          <span
                            className="te-badge rounded-full border px-2.5 py-0.5 text-[11px] font-medium"
                            data-badge-tone={isSelectedActive ? 'emerald' : 'amber'}
                            style={
                              isSelectedActive
                                ? {
                                    color: '#047857',
                                    backgroundColor: '#ECFDF5',
                                    borderColor: '#A7F3D0',
                                  }
                                : {
                                    color: '#B45309',
                                    backgroundColor: '#FFFBEB',
                                    borderColor: '#FDE68A',
                                  }
                            }
                          >
                            {isSelectedActive
                              ? 'Active'
                              : effectiveSelectedUser.membership_status === 'SUSPENDED'
                                ? 'Suspended'
                                : 'Inactive'}
                          </span>
                        </div>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 shrink-0">
                      <button
                        type="button"
                        onClick={() => openEditView(effectiveSelectedUser)}
                        className="te-btn te-btn-dark inline-flex items-center gap-1.5 rounded-lg bg-[#16181D] hover:bg-[#272A33] px-3.5 py-2 text-[12.5px] font-semibold text-white cursor-pointer transition-colors"
                      >
                        <EditIcon className="h-3.5 w-3.5" />
                        Edit Details &amp; Password
                      </button>
                      <button
                        type="button"
                        disabled={isSelectedSelf}
                        onClick={() => openDeletePrompt(effectiveSelectedUser)}
                        title={
                          isSelectedSelf
                            ? 'You cannot delete your own admin account'
                            : 'Delete or remove user'
                        }
                        className="te-btn inline-flex items-center gap-1.5 rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2 text-[12.5px] font-semibold text-[#B91C1C] hover:bg-[#FEE2E2] disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer transition-colors"
                      >
                        <TrashIcon className="h-3.5 w-3.5" />
                        Delete User
                      </button>
                    </div>
                  </div>

                  {/* Delete / Lead Reassignment Confirmation */}
                  {isConfirmingDelete && (
                    <div
                      role="alertdialog"
                      aria-labelledby="te-delete-user-heading"
                      className="rounded-2xl border border-[#FECACA] bg-[#FEF2F2] p-5 space-y-3"
                    >
                      <div className="space-y-1">
                        <h3
                          id="te-delete-user-heading"
                          className="text-[14.5px] font-semibold text-[#991B1B]"
                        >
                          {effectiveSelectedUser.has_other_organizations
                            ? `Remove ${effectiveSelectedUser.name} from ${organizationName}?`
                            : `Permanently delete ${effectiveSelectedUser.name} (${effectiveSelectedUser.email})?`}
                        </h3>
                        <p className="text-[12.5px] text-[#7F1D1D]">
                          {effectiveSelectedUser.has_other_organizations
                            ? 'This user belongs to other organizations, so only their membership in this organization will be removed.'
                            : 'This permanently deletes the account and revokes all access to this organization.'}
                        </p>
                      </div>

                      {effectiveSelectedUser.owned_leads_count > 0 && (
                        <div className="space-y-1.5">
                          <label
                            htmlFor="te-transfer-owner-select"
                            className="block text-[12.5px] font-semibold text-[#991B1B]"
                          >
                            Reassign {effectiveSelectedUser.owned_leads_count} owned lead(s) to:
                          </label>
                          {replacementCandidates.length === 0 ? (
                            <p className="text-[12.5px] text-[#991B1B]">
                              No active replacement member is available in this organization. Add or activate another user before deleting.
                            </p>
                          ) : (
                            <select
                              id="te-transfer-owner-select"
                              value={transferToUserId}
                              onChange={(e) => setTransferToUserId(e.target.value)}
                              disabled={isDeleting}
                              className="te-input w-full sm:w-96 rounded-lg border border-[#FCA5A5] bg-white px-3 py-2 text-[13px] text-[#111827]"
                            >
                              {replacementCandidates.map((candidate) => (
                                <option key={candidate.user_id} value={candidate.user_id}>
                                  {candidate.name} ({candidate.email}) — {candidate.role}
                                </option>
                              ))}
                            </select>
                          )}
                        </div>
                      )}

                      <div className="flex items-center justify-end gap-2 pt-1">
                        <button
                          type="button"
                          disabled={isDeleting}
                          onClick={() => setIsConfirmingDelete(false)}
                          className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-3.5 py-1.5 text-[12.5px] font-medium text-[#111827] hover:bg-[#F8FAFC] cursor-pointer"
                        >
                          Cancel
                        </button>
                        <button
                          type="button"
                          disabled={
                            isDeleting ||
                            (effectiveSelectedUser.owned_leads_count > 0 && !transferToUserId)
                          }
                          onClick={() => void handleConfirmDelete()}
                          className="te-btn rounded-lg bg-[#DC2626] hover:bg-[#B91C1C] px-4 py-1.5 text-[12.5px] font-semibold text-white disabled:opacity-60 cursor-pointer"
                        >
                          {isDeleting ? 'Deleting...' : 'Confirm Delete'}
                        </button>
                      </div>
                    </div>
                  )}

                  {/* User Account & Permissions Details Grid */}
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                    <div className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-5 space-y-3">
                      <h3 className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[#4B5563] border-b border-[#EEF1F4] pb-2">
                        Account Summary
                      </h3>
                      <dl className="divide-y divide-[#EEF1F4] text-[13px]">
                        <div className="py-2 flex items-center justify-between gap-2">
                          <dt className="text-[#6B7280]">Organization</dt>
                          <dd className="font-medium text-[#111827]">{organizationName}</dd>
                        </div>
                        <div className="py-2 flex items-center justify-between gap-2">
                          <dt className="text-[#6B7280]">Owned Leads</dt>
                          <dd className="font-semibold tabular-nums text-[#111827]">
                            {effectiveSelectedUser.owned_leads_count}
                          </dd>
                        </div>
                        <div className="py-2 flex items-center justify-between gap-2">
                          <dt className="text-[#6B7280]">Account Scope</dt>
                          <dd className="font-medium text-[#111827]">
                            {effectiveSelectedUser.has_other_organizations
                              ? 'Multi-organization'
                              : 'This organization only'}
                          </dd>
                        </div>
                        <div className="py-2 flex items-center justify-between gap-2">
                          <dt className="text-[#6B7280]">Added</dt>
                          <dd className="font-medium tabular-nums text-[#111827]">
                            {formatDisplayDateTime(effectiveSelectedUser.created_at)}
                          </dd>
                        </div>
                      </dl>
                    </div>

                    <div className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-5 space-y-3">
                      <h3 className="text-[11.5px] font-semibold uppercase tracking-[0.06em] text-[#4B5563] border-b border-[#EEF1F4] pb-2">
                        Role Capabilities
                      </h3>
                      <ul className="space-y-2 text-[12.5px] text-[#4B5563] leading-relaxed">
                        {effectiveSelectedUser.role === 'ADMIN' ? (
                          <>
                            <li>• Full read &amp; edit access to all leads in {organizationName}</li>
                            <li>• Can reassign lead ownership, share permissions, and archive/restore leads</li>
                            <li>• Can access Admin Management to add, edit, and remove users</li>
                          </>
                        ) : (
                          <>
                            <li>• Can create new leads and manage leads they own</li>
                            <li>• Can view or edit leads explicitly shared with them</li>
                            <li>• Can use universal search for phone/email/ID lookup; no admin panel access</li>
                          </>
                        )}
                      </ul>
                    </div>
                  </div>
                </section>
              )}

              {panelMode === 'detail' && !effectiveSelectedUser && !isLoading && (
                <div className="te-card-surface rounded-2xl border border-[#E5E7EB] bg-white p-8 text-center space-y-3">
                  <p className="text-[14px] font-semibold text-[#111827]">
                    No user selected
                  </p>
                  <p className="text-[13px] text-[#6B7280]">
                    Select a team member from the left directory or add a new user to get started.
                  </p>
                  <button
                    type="button"
                    onClick={openCreateView}
                    className="te-btn te-btn-accent inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-[13px] font-semibold bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] text-white cursor-pointer"
                  >
                    <PlusIcon className="h-4 w-4" />
                    Add New User
                  </button>
                </div>
              )}
            </div>
          </main>
        </div>
      </div>
    </div>
  )
}
