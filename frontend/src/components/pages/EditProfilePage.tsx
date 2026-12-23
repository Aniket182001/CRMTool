import { type ChangeEvent, type FormEvent, useId, useRef, useState } from 'react'
import { updateMyProfile, updateSystemIcon } from '../../api/auth'
import { useAuth } from '../../context/auth-context'
import { getEffectiveAvatarUrl, getUserInitials, processAvatarFile } from '../../utils/avatar'
import { getErrorMessage } from '../../utils/errors'
import { ChevronLeftIcon, EditIcon, LockIcon, TrashIcon } from '../common/Icons'

interface EditProfilePageProps {
  onBackToWorkspace: () => void
  onOpenAdminManagement?: () => void
}

export function EditProfilePage({
  onBackToWorkspace,
  onOpenAdminManagement,
}: EditProfilePageProps) {
  const { user, setUserProfile, refreshUser } = useAuth()
  const nameInputId = useId()
  const phoneInputId = useId()
  const emailInputId = useId()
  const userPhotoInputId = useId()
  const systemIconInputId = useId()

  const userPhotoInputRef = useRef<HTMLInputElement>(null)
  const systemIconInputRef = useRef<HTMLInputElement>(null)

  const [nameDraft, setNameDraft] = useState(user?.name ?? '')
  const [phoneDraft, setPhoneDraft] = useState(user?.phone ?? '')
  const [avatarDraft, setAvatarDraft] = useState<string | null>(user?.avatar_url ?? null)
  const [isProcessingAvatar, setIsProcessingAvatar] = useState(false)
  const [isSavingProfile, setIsSavingProfile] = useState(false)
  const [profileError, setProfileError] = useState<string | null>(null)
  const [profileNotice, setProfileNotice] = useState<string | null>(null)

  const [systemIconDraft, setSystemIconDraft] = useState<string | null>(
    user?.system_icon_url ?? null,
  )
  const [isProcessingSystemIcon, setIsProcessingSystemIcon] = useState(false)
  const [isSavingSystemIcon, setIsSavingSystemIcon] = useState(false)
  const [systemIconError, setSystemIconError] = useState<string | null>(null)
  const [systemIconNotice, setSystemIconNotice] = useState<string | null>(null)

  if (!user || !user.role) return null

  const isSystemAdmin = user.role === 'ADMIN'
  const previewAvatarUrl = getEffectiveAvatarUrl({
    avatar_url: avatarDraft,
    system_icon_url: user.system_icon_url,
  })
  const isUsingSystemDefault = !avatarDraft && Boolean(user.system_icon_url)
  const isProfileDirty =
    nameDraft.trim() !== user.name ||
    (phoneDraft.trim() || null) !== (user.phone ?? null) ||
    avatarDraft !== (user.avatar_url ?? null)
  const isSystemIconDirty = systemIconDraft !== (user.system_icon_url ?? null)

  async function handleSelectUserPhoto(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setProfileError(null)
    setProfileNotice(null)
    setIsProcessingAvatar(true)
    try {
      const dataUrl = await processAvatarFile(file)
      setAvatarDraft(dataUrl)
    } catch (err) {
      setProfileError(err instanceof Error ? err.message : 'Unable to process profile photo.')
    } finally {
      setIsProcessingAvatar(false)
    }
  }

  async function handleSaveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSavingProfile || isProcessingAvatar) return
    setProfileError(null)
    setProfileNotice(null)

    const trimmedName = nameDraft.trim()
    if (!trimmedName) {
      setProfileError('Full name is required.')
      return
    }

    setIsSavingProfile(true)
    try {
      const updated = await updateMyProfile({
        name: trimmedName,
        phone: phoneDraft.trim() ? phoneDraft.trim() : null,
        avatar_url: avatarDraft,
      })
      setUserProfile(updated)
      setNameDraft(updated.name)
      setPhoneDraft(updated.phone ?? '')
      setAvatarDraft(updated.avatar_url ?? null)
      setProfileNotice('Profile saved successfully.')
    } catch (err) {
      setProfileError(getErrorMessage(err, 'Unable to update your profile.'))
    } finally {
      setIsSavingProfile(false)
    }
  }

  async function handleSelectSystemIcon(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setSystemIconError(null)
    setSystemIconNotice(null)
    setIsProcessingSystemIcon(true)
    try {
      const dataUrl = await processAvatarFile(file)
      setSystemIconDraft(dataUrl)
    } catch (err) {
      setSystemIconError(err instanceof Error ? err.message : 'Unable to process system icon.')
    } finally {
      setIsProcessingSystemIcon(false)
    }
  }

  async function handleSaveSystemIcon(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!isSystemAdmin || isSavingSystemIcon || isProcessingSystemIcon) return
    setSystemIconError(null)
    setSystemIconNotice(null)
    setIsSavingSystemIcon(true)
    try {
      const res = await updateSystemIcon(systemIconDraft)
      setSystemIconDraft(res.icon_url ?? null)
      await refreshUser()
      setSystemIconNotice(
        res.icon_url
          ? 'System profile icon updated. Users without a personal photo will see it automatically.'
          : 'System profile icon removed.',
      )
    } catch (err) {
      setSystemIconError(getErrorMessage(err, 'Unable to update system profile icon.'))
    } finally {
      setIsSavingSystemIcon(false)
    }
  }

  return (
    <main
      aria-label="Edit Profile"
      className="te-workspace-body flex-1 min-h-0 flex flex-col"
    >
      <div className="te-pane te-pane-scroll flex-1 min-h-0 flex flex-col bg-[#F6F7F8]">
      <div className="te-pane-header px-4 sm:px-6 py-3.5 border-b border-[#E5E7EB] bg-white flex flex-wrap items-center justify-between gap-3 shrink-0">
        <div className="flex flex-wrap items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={onBackToWorkspace}
            className="te-btn inline-flex items-center gap-1.5 rounded-lg border border-[#E5E7EB] bg-white px-3 py-1.5 text-[12.5px] font-semibold text-[#111827] hover:bg-[#F8FAFC] transition-colors cursor-pointer shrink-0"
          >
            <ChevronLeftIcon className="h-4 w-4 text-[#4B5563]" />
            Back to ERP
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
              <EditIcon className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <h1 className="text-[16px] font-semibold tracking-[-0.015em] text-[#111827] truncate">
                Edit Profile
              </h1>
              <p className="text-[12px] text-[#6B7280] truncate">
                Manage your profile photo, display name, and phone number
              </p>
            </div>
          </div>
        </div>

        <span
          data-badge-tone={isSystemAdmin ? 'blue' : 'slate'}
          className={`te-badge rounded-md border px-2 py-1 text-[11px] font-semibold tracking-wide ${
            isSystemAdmin
              ? 'bg-[#EFF6FF] text-[#0A66FF] border-[#BFDBFE]'
              : 'bg-[#F8FAFC] text-[#4B5563] border-[#E5E7EB]'
          }`}
        >
          {user.role}
        </span>
      </div>

      <div className="flex-1 overflow-y-auto te-scroll-pane px-4 sm:px-6 py-6">
        <div
          className={`mx-auto w-full grid gap-5 ${
            isSystemAdmin ? 'max-w-5xl grid-cols-1 lg:grid-cols-12' : 'max-w-2xl grid-cols-1'
          }`}
        >
          {/* Personal Profile Card */}
          <section
            aria-labelledby="profile-details-heading"
            className={`te-card-surface rounded-xl border border-[#E5E7EB] bg-white p-5 sm:p-6 shadow-[0_1px_2px_rgba(17,24,39,0.03)] ${
              isSystemAdmin ? 'lg:col-span-7' : ''
            }`}
          >
            <div className="pb-3.5 mb-5 border-b border-[#EEF1F4]">
              <h2
                id="profile-details-heading"
                className="text-[15px] font-semibold text-[#111827]"
              >
                Personal Profile
              </h2>
              <p className="text-[12.5px] text-[#6B7280] mt-0.5">
                Update your profile photo, name, and contact number. Email changes are restricted to
                admins of the system.
              </p>
            </div>

            <form onSubmit={(e) => void handleSaveProfile(e)} className="space-y-5">
              {profileError && (
                <div
                  role="status"
                  aria-live="polite"
                  className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-2.5 text-[12.5px] text-[#B91C1C]"
                >
                  {profileError}
                </div>
              )}

              {profileNotice && (
                <div
                  role="status"
                  aria-live="polite"
                  className="rounded-lg border border-[#BBF7D0] bg-[#ECFDF3] px-3.5 py-2.5 text-[12.5px] text-[#166534]"
                >
                  {profileNotice}
                </div>
              )}

              {/* Profile Photo Picker */}
              <div className="flex flex-col sm:flex-row sm:items-center gap-4 rounded-xl border border-[#E5E7EB] bg-[#F8FAFC] p-4">
                <div className="te-avatar-ring h-20 w-20 shrink-0 rounded-full p-[2.5px] bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_0_12px_rgba(31,162,255,0.3)]">
                  <div className="te-avatar-inner h-full w-full rounded-full overflow-hidden bg-white flex items-center justify-center">
                    {previewAvatarUrl ? (
                      <img
                        src={previewAvatarUrl}
                        alt={`${nameDraft.trim() || user.name} profile`}
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <span className="text-[20px] font-semibold text-[#111827]">
                        {getUserInitials(nameDraft.trim() || user.name)}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex-1 min-w-0 space-y-2">
                  <div>
                    <label
                      htmlFor={userPhotoInputId}
                      className="block text-[13px] font-semibold text-[#111827]"
                    >
                      Profile Photo
                    </label>
                    <p className="text-[12px] text-[#6B7280] mt-0.5">
                      {avatarDraft
                        ? 'Custom profile photo selected.'
                        : isUsingSystemDefault
                          ? 'Using the system default profile icon automatically.'
                          : 'No personal photo set. Upload PNG, JPEG, WebP, or GIF.'}
                    </p>
                  </div>

                  <input
                    ref={userPhotoInputRef}
                    id={userPhotoInputId}
                    type="file"
                    accept="image/png,image/jpeg,image/webp,image/gif"
                    onChange={(e) => void handleSelectUserPhoto(e)}
                    disabled={isProcessingAvatar || isSavingProfile}
                    className="sr-only"
                  />

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => userPhotoInputRef.current?.click()}
                      disabled={isProcessingAvatar || isSavingProfile}
                      className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-3 py-1.5 text-[12px] font-semibold text-[#111827] hover:bg-[#F8FAFC] disabled:opacity-60 cursor-pointer transition-colors"
                    >
                      {isProcessingAvatar
                        ? 'Processing...'
                        : avatarDraft
                          ? 'Change Photo'
                          : 'Upload Photo'}
                    </button>

                    {avatarDraft && (
                      <button
                        type="button"
                        onClick={() => {
                          setAvatarDraft(null)
                          setProfileError(null)
                          setProfileNotice(null)
                        }}
                        disabled={isProcessingAvatar || isSavingProfile}
                        className="te-btn inline-flex items-center gap-1 rounded-lg border border-[#FECACA] bg-white px-3 py-1.5 text-[12px] font-medium text-[#B91C1C] hover:bg-[#FEF2F2] disabled:opacity-60 cursor-pointer transition-colors"
                      >
                        <TrashIcon className="h-3.5 w-3.5" />
                        Remove Photo
                      </button>
                    )}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label htmlFor={nameInputId} className="block text-[12.5px] font-medium text-[#111827]">
                    Full Name <span className="text-[#DC2626]">*</span>
                  </label>
                  <input
                    id={nameInputId}
                    name="name"
                    type="text"
                    required
                    maxLength={255}
                    autoComplete="name"
                    value={nameDraft}
                    onChange={(e) => {
                      setNameDraft(e.target.value)
                      if (profileError) setProfileError(null)
                      if (profileNotice) setProfileNotice(null)
                    }}
                    disabled={isSavingProfile}
                    className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-3 py-2 text-[13px] text-[#111827]"
                  />
                </div>

                <div className="space-y-1.5">
                  <label htmlFor={phoneInputId} className="block text-[12.5px] font-medium text-[#111827]">
                    Phone Number
                  </label>
                  <input
                    id={phoneInputId}
                    name="phone"
                    type="tel"
                    maxLength={30}
                    autoComplete="tel"
                    placeholder="e.g. +91 98765 43210"
                    value={phoneDraft}
                    onChange={(e) => {
                      setPhoneDraft(e.target.value)
                      if (profileError) setProfileError(null)
                      if (profileNotice) setProfileNotice(null)
                    }}
                    disabled={isSavingProfile}
                    className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F8FAFC] focus:bg-white px-3 py-2 text-[13px] text-[#111827]"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <label
                    htmlFor={emailInputId}
                    className="block text-[12.5px] font-medium text-[#111827]"
                  >
                    Email Address
                  </label>
                  <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[#6B7280]">
                    <LockIcon className="h-3 w-3" />
                    Locked · Admin only
                  </span>
                </div>
                <input
                  id={emailInputId}
                  name="email"
                  type="email"
                  value={user.email}
                  readOnly
                  disabled
                  aria-describedby={`${emailInputId}-help`}
                  className="te-input w-full rounded-lg border border-[#E5E7EB] bg-[#F3F4F6] px-3 py-2 text-[13px] text-[#6B7280] cursor-not-allowed"
                />
                <p id={`${emailInputId}-help`} className="text-[11.5px] text-[#6B7280]">
                  Email can only be modified by an admin of the system.
                  {isSystemAdmin && onOpenAdminManagement && (
                    <>
                      {' '}
                      <button
                        type="button"
                        onClick={onOpenAdminManagement}
                        className="font-semibold text-[#0A66FF] hover:underline cursor-pointer"
                      >
                        Open Admin Management
                      </button>
                    </>
                  )}
                </p>
              </div>

              <div className="pt-2 flex items-center justify-end gap-2.5 border-t border-[#EEF1F4]">
                <button
                  type="submit"
                  disabled={isSavingProfile || isProcessingAvatar || !isProfileDirty}
                  className="te-btn te-btn-accent rounded-lg px-4 py-2 text-[13px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-55 transition-all cursor-pointer disabled:cursor-not-allowed"
                >
                  {isSavingProfile ? 'Saving Profile...' : 'Save Profile'}
                </button>
              </div>
            </form>
          </section>

          {/* System Profile Icon Card (Admin Only) */}
          {isSystemAdmin && (
            <section
              aria-labelledby="system-icon-heading"
              className="te-card-surface rounded-xl border border-[#E5E7EB] bg-white p-5 sm:p-6 shadow-[0_1px_2px_rgba(17,24,39,0.03)] lg:col-span-5 flex flex-col justify-between"
            >
              <div>
                <div className="pb-3.5 mb-5 border-b border-[#EEF1F4]">
                  <div className="flex items-center justify-between gap-2">
                    <h2 id="system-icon-heading" className="text-[15px] font-semibold text-[#111827]">
                      System Profile Icon
                    </h2>
                    <span
                      data-badge-tone="blue"
                      className="te-badge rounded-md border border-[#BFDBFE] bg-[#EFF6FF] px-1.5 py-0.5 text-[10px] font-semibold text-[#0A66FF]"
                    >
                      Admin Only
                    </span>
                  </div>
                  <p className="text-[12.5px] text-[#6B7280] mt-0.5">
                    Default profile image across the system whenever a user has not uploaded a
                    personal photo.
                  </p>
                </div>

                <form id="te-system-icon-form" onSubmit={(e) => void handleSaveSystemIcon(e)} className="space-y-4">
                  {systemIconError && (
                    <div
                      role="status"
                      aria-live="polite"
                      className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-[12px] text-[#B91C1C]"
                    >
                      {systemIconError}
                    </div>
                  )}

                  {systemIconNotice && (
                    <div
                      role="status"
                      aria-live="polite"
                      className="rounded-lg border border-[#BBF7D0] bg-[#ECFDF3] px-3 py-2 text-[12px] text-[#166534]"
                    >
                      {systemIconNotice}
                    </div>
                  )}

                  <div className="flex flex-col items-center text-center gap-3 rounded-xl border border-[#E5E7EB] bg-[#F8FAFC] p-5">
                    <div className="h-24 w-24 rounded-full border-2 border-[#E5E7EB] bg-white overflow-hidden flex items-center justify-center shadow-xs">
                      {systemIconDraft ? (
                        <img
                          src={systemIconDraft}
                          alt="System default profile icon"
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <span className="text-[22px] font-semibold text-[#4B5563]">
                          TE
                        </span>
                      )}
                    </div>

                    <div className="space-y-1">
                      <label
                        htmlFor={systemIconInputId}
                        className="block text-[13px] font-semibold text-[#111827]"
                      >
                        {systemIconDraft ? 'System icon set' : 'No system icon set'}
                      </label>
                      <p className="text-[11.5px] text-[#6B7280]">
                        PNG, JPEG, WebP, or GIF. Automatically applies as default avatar for all
                        system users.
                      </p>
                    </div>

                    <input
                      ref={systemIconInputRef}
                      id={systemIconInputId}
                      type="file"
                      accept="image/png,image/jpeg,image/webp,image/gif"
                      onChange={(e) => void handleSelectSystemIcon(e)}
                      disabled={isProcessingSystemIcon || isSavingSystemIcon}
                      className="sr-only"
                    />

                    <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => systemIconInputRef.current?.click()}
                        disabled={isProcessingSystemIcon || isSavingSystemIcon}
                        className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-3 py-1.5 text-[12px] font-semibold text-[#111827] hover:bg-[#F8FAFC] disabled:opacity-60 cursor-pointer transition-colors"
                      >
                        {isProcessingSystemIcon
                          ? 'Processing...'
                          : systemIconDraft
                            ? 'Change System Icon'
                            : 'Upload System Icon'}
                      </button>

                      {systemIconDraft && (
                        <button
                          type="button"
                          onClick={() => {
                            setSystemIconDraft(null)
                            setSystemIconError(null)
                            setSystemIconNotice(null)
                          }}
                          disabled={isProcessingSystemIcon || isSavingSystemIcon}
                          className="te-btn inline-flex items-center gap-1 rounded-lg border border-[#FECACA] bg-white px-3 py-1.5 text-[12px] font-medium text-[#B91C1C] hover:bg-[#FEF2F2] disabled:opacity-60 cursor-pointer transition-colors"
                        >
                          <TrashIcon className="h-3.5 w-3.5" />
                          Remove
                        </button>
                      )}
                    </div>
                  </div>
                </form>
              </div>

              <div className="pt-4 mt-4 flex items-center justify-end border-t border-[#EEF1F4]">
                <button
                  type="submit"
                  form="te-system-icon-form"
                  disabled={isSavingSystemIcon || isProcessingSystemIcon || !isSystemIconDirty}
                  className="te-btn te-btn-accent rounded-lg px-4 py-2 text-[13px] font-semibold text-white bg-[linear-gradient(135deg,#1FA2FF_0%,#0A66FF_100%)] shadow-[0_3px_10px_rgba(10,102,255,0.22)] hover:brightness-95 disabled:opacity-55 transition-all cursor-pointer disabled:cursor-not-allowed"
                >
                  {isSavingSystemIcon ? 'Saving Icon...' : 'Save System Icon'}
                </button>
              </div>
            </section>
          )}
        </div>
      </div>
      </div>
    </main>
  )
}
