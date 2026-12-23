import { useCallback, useEffect, useId, useRef, useState } from 'react'
import {
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  updateNotificationPreferences,
} from '../../api/notifications'
import type {
  NotificationItem,
  NotificationListResponse,
} from '../../types/notification'
import { getErrorMessage } from '../../utils/errors'
import {
  type DesktopNotificationPermissionState,
  formatNotificationRelativeTime,
  getDesktopNotificationPermission,
  loadAlertedNotificationIds,
  parseNotificationTimestampMs,
  persistAlertedNotificationIds,
  playNotificationChime,
  primeNotificationAudio,
  requestDesktopNotificationPermission,
  showDesktopNotification,
} from '../../utils/notifications'
import {
  BellIcon,
  CheckIcon,
  VolumeOffIcon,
  VolumeOnIcon,
} from '../common/Icons'

const POLL_INTERVAL_MS = 20_000
const RECENT_INITIAL_ALERT_WINDOW_MS = 120_000
const MAX_NOTIFICATIONS_DISPLAY = 30
const MAX_DESKTOP_POPUPS_PER_BATCH = 2

interface NotificationCenterProps {
  userId: string
  refreshNonce?: number
  onOpenLead?: (leadId: string) => void | Promise<void>
}

function getEventToneLabel(eventType: string): string {
  switch (eventType) {
    case 'lead_assigned':
      return 'Assigned'
    case 'lead_shared':
    case 'lead_access_updated':
      return 'Shared'
    case 'lead_commented':
      return 'Comment'
    case 'lead_status_changed':
      return 'Status'
    case 'followup_due_soon':
      return 'Due soon'
    case 'followup_overdue':
      return 'Overdue'
    default:
      return 'Update'
  }
}

function getEventBadgeTone(eventType: string): string {
  switch (eventType) {
    case 'followup_overdue':
      return 'red'
    case 'followup_due_soon':
      return 'amber'
    case 'lead_assigned':
    case 'lead_shared':
    case 'lead_access_updated':
      return 'blue'
    default:
      return 'slate'
  }
}

function getEventBadgeClasses(eventType: string): string {
  switch (eventType) {
    case 'followup_overdue':
      return 'bg-[#FEF2F2] text-[#B91C1C] border-[#FECACA]'
    case 'followup_due_soon':
      return 'bg-[#FFFBEB] text-[#92400E] border-[#FDE68A]'
    case 'lead_assigned':
    case 'lead_shared':
    case 'lead_access_updated':
      return 'bg-[#EFF6FF] text-[#0A66FF] border-[#BFDBFE]'
    default:
      return 'bg-[#F8FAFC] text-[#4B5563] border-[#E5E7EB]'
  }
}

export function NotificationCenter({
  userId,
  refreshNonce = 0,
  onOpenLead,
}: NotificationCenterProps) {
  const panelId = useId()
  const containerRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)

  const [isOpen, setIsOpen] = useState(false)
  const [data, setData] = useState<NotificationListResponse | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [isSavingMute, setIsSavingMute] = useState(false)
  const [isMarkingAll, setIsMarkingAll] = useState(false)
  const [markingId, setMarkingId] = useState<string | null>(null)
  const [liveAnnouncement, setLiveAnnouncement] = useState('')
  const [desktopPermission, setDesktopPermission] =
    useState<DesktopNotificationPermissionState>(() =>
      getDesktopNotificationPermission(),
    )

  const alertedIdsRef = useRef<Set<string>>(
    new Set(loadAlertedNotificationIds(userId)),
  )
  const isFirstPollRef = useRef(true)
  const onOpenLeadRef = useRef(onOpenLead)
  useEffect(() => {
    onOpenLeadRef.current = onOpenLead
  }, [onOpenLead])

  const handleOpenNotification = useCallback(
    async (item: NotificationItem, navigateToLead = true) => {
      setActionError(null)
      if (!item.is_read) {
        setMarkingId(item.id)
        try {
          const res = await markNotificationRead(item.id)
          setData((prev) =>
            prev
              ? {
                  ...prev,
                  unread_count: res.unread_count,
                  items: prev.items.map((existing) =>
                    existing.id === item.id ? res.notification : existing,
                  ),
                }
              : prev,
          )
        } catch (err) {
          setActionError(getErrorMessage(err, 'Unable to update notification status.'))
        } finally {
          setMarkingId(null)
        }
      }

      if (navigateToLead && item.lead_id && onOpenLeadRef.current) {
        setIsOpen(false)
        await onOpenLeadRef.current(item.lead_id)
      }
    },
    [],
  )

  const fetchNotifications = useCallback(
    (signal?: AbortSignal) => {
      if (!userId) return Promise.resolve()
      return listNotifications(
        { limit: MAX_NOTIFICATIONS_DISPLAY, offset: 0 },
        signal,
      )
        .then((res) => {
          if (signal?.aborted) return

          setData(res)
          setLoadError(null)
          setIsLoading(false)
          setDesktopPermission(getDesktopNotificationPermission())

          const nowMs = Date.now()
          const isInitialPoll = isFirstPollRef.current
          isFirstPollRef.current = false

          const freshUnread: NotificationItem[] = []
          let recordedNewIds = false

          for (const item of res.items) {
            if (!item.is_read && !alertedIdsRef.current.has(item.id)) {
              alertedIdsRef.current.add(item.id)
              recordedNewIds = true

              const createdMs = parseNotificationTimestampMs(item.created_at)
              const isRecent =
                Number.isNaN(createdMs) ||
                nowMs - createdMs <= RECENT_INITIAL_ALERT_WINDOW_MS

              if (!isInitialPoll || isRecent) {
                freshUnread.push(item)
              }
            }
          }

          if (recordedNewIds) {
            persistAlertedNotificationIds(
              userId,
              Array.from(alertedIdsRef.current),
            )
          }

          if (freshUnread.length > 0) {
            setLiveAnnouncement(
              freshUnread.length === 1
                ? `New notification: ${freshUnread[0].title}. ${freshUnread[0].message}`
                : `${freshUnread.length} new notifications received.`,
            )

            if (!res.sound_muted) {
              void playNotificationChime()
            }

            if (getDesktopNotificationPermission() === 'granted') {
              for (const item of freshUnread.slice(0, MAX_DESKTOP_POPUPS_PER_BATCH)) {
                showDesktopNotification(item, (clicked) => {
                  void handleOpenNotification(clicked, true)
                })
              }
            }
          }
        })
        .catch((err) => {
          if (signal?.aborted) return
          setLoadError(getErrorMessage(err, 'Unable to load notifications.'))
          setIsLoading(false)
        })
    },
    [handleOpenNotification, userId],
  )

  useEffect(() => {
    const controller = new AbortController()
    void fetchNotifications(controller.signal)
    return () => controller.abort()
  }, [fetchNotifications, refreshNonce])

  useEffect(() => {
    const intervalId = window.setInterval(() => {
      void fetchNotifications()
    }, POLL_INTERVAL_MS)

    function handleWindowWake() {
      if (document.visibilityState === 'visible') {
        setDesktopPermission(getDesktopNotificationPermission())
        void fetchNotifications()
      }
    }

    window.addEventListener('focus', handleWindowWake)
    document.addEventListener('visibilitychange', handleWindowWake)
    return () => {
      window.clearInterval(intervalId)
      window.removeEventListener('focus', handleWindowWake)
      document.removeEventListener('visibilitychange', handleWindowWake)
    }
  }, [fetchNotifications])

  useEffect(() => {
    if (!isOpen) return

    function handlePointerDown(event: MouseEvent) {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false)
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        setIsOpen(false)
        triggerRef.current?.focus()
      }
    }

    document.addEventListener('mousedown', handlePointerDown)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [isOpen])

  async function handleToggleOpen() {
    primeNotificationAudio()
    setDesktopPermission(getDesktopNotificationPermission())
    const nextOpen = !isOpen
    setIsOpen(nextOpen)
    if (nextOpen) {
      setActionError(null)
      void fetchNotifications()
    }
  }

  async function handleToggleMute() {
    if (isSavingMute) return
    primeNotificationAudio()
    const currentMuted = data?.sound_muted ?? false
    const nextMuted = !currentMuted
    setIsSavingMute(true)
    setActionError(null)
    try {
      const res = await updateNotificationPreferences(nextMuted)
      setData((prev) =>
        prev ? { ...prev, sound_muted: res.sound_muted } : prev,
      )
      if (!res.sound_muted) {
        void playNotificationChime()
      }
    } catch (err) {
      setActionError(
        getErrorMessage(err, 'Unable to update notification sound preference.'),
      )
    } finally {
      setIsSavingMute(false)
    }
  }

  async function handleRequestDesktopPermission() {
    primeNotificationAudio()
    setActionError(null)
    const nextState = await requestDesktopNotificationPermission()
    setDesktopPermission(nextState)
  }

  async function handleMarkAllRead() {
    if (isMarkingAll || (data?.unread_count ?? 0) === 0) return
    setIsMarkingAll(true)
    setActionError(null)
    try {
      const res = await markAllNotificationsRead()
      const nowIso = new Date().toISOString()
      setData((prev) =>
        prev
          ? {
              ...prev,
              unread_count: res.unread_count,
              items: prev.items.map((item) =>
                item.is_read ? item : { ...item, is_read: true, read_at: nowIso },
              ),
            }
          : prev,
      )
    } catch (err) {
      setActionError(getErrorMessage(err, 'Unable to mark notifications as read.'))
    } finally {
      setIsMarkingAll(false)
    }
  }

  const items = data?.items ?? []
  const unreadCount = data?.unread_count ?? 0
  const soundMuted = data?.sound_muted ?? false
  const unreadBadgeText = unreadCount > 99 ? '99+' : String(unreadCount)

  return (
    <div ref={containerRef} className="relative">
      <button
        ref={triggerRef}
        type="button"
        onClick={() => void handleToggleOpen()}
        aria-expanded={isOpen}
        aria-controls={panelId}
        aria-label={
          unreadCount > 0
            ? `Notifications (${unreadCount} unread)`
            : 'Notifications'
        }
        title={
          unreadCount > 0
            ? `Notifications (${unreadCount} unread)`
            : 'Notifications'
        }
        className="te-btn te-header-control relative inline-flex h-9 w-9 items-center justify-center rounded-lg border border-[#E5E7EB] bg-white text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] hover:border-[#D1D5DB] transition-colors cursor-pointer"
      >
        <BellIcon className="h-4 w-4 shrink-0" />
        {unreadCount > 0 && (
          <span
            aria-hidden="true"
            className="te-notif-count-badge absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-[#EF4444] text-white text-[10px] font-bold leading-none flex items-center justify-center shadow-sm tabular-nums ring-2 ring-white"
          >
            {unreadBadgeText}
          </span>
        )}
      </button>

      <div aria-live="polite" className="sr-only">
        {liveAnnouncement}
      </div>

      {isOpen && (
        <div
          id={panelId}
          role="region"
          aria-label="Notification center"
          className="te-menu-surface fixed sm:absolute left-2 right-2 sm:left-auto sm:right-0 top-[62px] sm:top-full sm:mt-2 sm:w-[390px] max-w-[calc(100vw-1rem)] z-50 rounded-xl border border-[#E5E7EB] bg-white shadow-xl overflow-hidden"
        >
          <div className="px-3.5 py-2.5 border-b border-[#EEF1F4] bg-[#F8FAFC] flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <span className="text-[13px] font-semibold text-[#111827]">
                Notifications
              </span>
              {unreadCount > 0 ? (
                <span
                  data-badge-tone="blue"
                  className="te-badge rounded-full border border-[#BFDBFE] bg-[#EFF6FF] px-2 py-0.5 text-[10.5px] font-semibold text-[#0A66FF] tabular-nums"
                >
                  {unreadCount} unread
                </span>
              ) : (
                <span className="text-[11px] text-[#6B7280]">All caught up</span>
              )}
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={() => void handleToggleMute()}
                disabled={isSavingMute}
                aria-pressed={soundMuted}
                aria-label={
                  soundMuted
                    ? 'Unmute notification sound'
                    : 'Mute notification sound'
                }
                title={
                  soundMuted
                    ? 'Sound muted (click to unmute)'
                    : 'Sound on (click to mute)'
                }
                className="te-btn inline-flex items-center gap-1 rounded-lg border border-[#E5E7EB] bg-white px-2 py-1 min-h-[28px] text-[11px] font-medium text-[#4B5563] hover:bg-[#F8FAFC] hover:text-[#111827] disabled:opacity-50 transition-colors cursor-pointer"
              >
                {soundMuted ? (
                  <VolumeOffIcon className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <VolumeOnIcon className="h-3.5 w-3.5 shrink-0 text-[#0A66FF]" />
                )}
                <span>{soundMuted ? 'Muted' : 'Sound on'}</span>
              </button>

              <button
                type="button"
                onClick={() => void handleMarkAllRead()}
                disabled={isMarkingAll || unreadCount === 0}
                className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-2 py-1 min-h-[28px] text-[11px] font-medium text-[#111827] hover:bg-[#F8FAFC] disabled:opacity-45 disabled:cursor-not-allowed transition-colors cursor-pointer"
              >
                {isMarkingAll ? 'Marking...' : 'Mark all read'}
              </button>
            </div>
          </div>

          <div className="px-3.5 py-2 border-b border-[#EEF1F4] flex items-center justify-between gap-2 text-[11.5px]">
            {desktopPermission === 'granted' ? (
              <span className="inline-flex items-center gap-1.5 text-[#166534] font-medium">
                <CheckIcon className="h-3.5 w-3.5 shrink-0" />
                Desktop alerts active
              </span>
            ) : desktopPermission === 'default' ? (
              <>
                <span className="text-[#4B5563]">
                  Desktop alerts are off
                </span>
                <button
                  type="button"
                  onClick={() => void handleRequestDesktopPermission()}
                  className="te-btn shrink-0 rounded-md border border-[#BFDBFE] bg-[#EFF6FF] px-2.5 py-1 min-h-[26px] text-[11px] font-semibold text-[#0A66FF] hover:brightness-95 transition-all cursor-pointer"
                >
                  Enable desktop alerts
                </button>
              </>
            ) : desktopPermission === 'denied' ? (
              <span className="text-[#6B7280]">
                Desktop alerts blocked by browser. In-app log remains active.
              </span>
            ) : (
              <span className="text-[#6B7280]">
                Desktop alerts unavailable in this browser.
              </span>
            )}
          </div>

          {actionError && (
            <div
              role="alert"
              className="px-3.5 py-2 border-b border-[#FECACA] bg-[#FEF2F2] text-[11.5px] text-[#B91C1C]"
            >
              {actionError}
            </div>
          )}

          <div className="max-h-[340px] overflow-y-auto divide-y divide-[#EEF1F4]">
            {isLoading && items.length === 0 ? (
              <div className="px-4 py-6 text-center text-[12.5px] text-[#6B7280]">
                Loading notifications...
              </div>
            ) : loadError && items.length === 0 ? (
              <div className="px-4 py-5 space-y-2 text-center">
                <p className="text-[12.5px] text-[#B91C1C]">{loadError}</p>
                <button
                  type="button"
                  onClick={() => void fetchNotifications()}
                  className="te-btn rounded-lg border border-[#E5E7EB] bg-white px-3 py-1.5 text-[11.5px] font-medium text-[#111827] hover:bg-[#F8FAFC] cursor-pointer"
                >
                  Retry
                </button>
              </div>
            ) : items.length === 0 ? (
              <div className="px-4 py-8 text-center space-y-1">
                <p className="text-[13px] font-medium text-[#111827]">
                  No notifications yet
                </p>
                <p className="text-[12px] text-[#6B7280]">
                  Lead assignments, shared access, status changes, comments, and follow-up alerts appear here.
                </p>
              </div>
            ) : (
              items.map((item) => {
                const badgeTone = getEventBadgeTone(item.event_type)
                const isItemBusy = markingId === item.id
                return (
                  <div
                    key={item.id}
                    className={`flex items-start gap-2 px-3.5 py-2.5 transition-colors ${
                      item.is_read ? '' : 'te-notif-unread bg-[#EFF6FF]/65'
                    }`}
                  >
                    <button
                      type="button"
                      disabled={isItemBusy}
                      onClick={() => void handleOpenNotification(item, true)}
                      className="min-w-0 flex-1 text-left space-y-1 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#0A66FF]/40 cursor-pointer"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          {!item.is_read && (
                            <span
                              aria-label="Unread"
                              className="h-2 w-2 shrink-0 rounded-full bg-[#0A66FF]"
                            />
                          )}
                          <span
                            data-badge-tone={badgeTone}
                            className={`te-badge shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-semibold leading-none ${getEventBadgeClasses(
                              item.event_type,
                            )}`}
                          >
                            {getEventToneLabel(item.event_type)}
                          </span>
                          {item.lead_code && (
                            <span className="shrink-0 font-mono text-[10.5px] font-medium text-[#4B5563]">
                              {item.lead_code}
                            </span>
                          )}
                        </div>
                        <span className="shrink-0 text-[10.5px] text-[#6B7280] tabular-nums">
                          {formatNotificationRelativeTime(item.created_at)}
                        </span>
                      </div>

                      <p
                        className={`text-[12.5px] leading-snug text-[#111827] ${
                          item.is_read ? 'font-medium' : 'font-semibold'
                        }`}
                      >
                        {item.title}
                      </p>
                      <p className="text-[12px] leading-snug text-[#4B5563]">
                        {item.message}
                      </p>
                      <p className="text-[10.5px] text-[#6B7280]">
                        {item.actor_name ? `By ${item.actor_name}` : 'System reminder'}
                        {item.lead_id ? ' · Click to open lead' : ''}
                      </p>
                    </button>

                    {!item.is_read && (
                      <button
                        type="button"
                        disabled={isItemBusy}
                        onClick={() => void handleOpenNotification(item, false)}
                        aria-label={`Mark "${item.title}" as read`}
                        title="Mark as read"
                        className="te-btn mt-0.5 h-7 w-7 shrink-0 rounded-md border border-transparent flex items-center justify-center text-[#6B7280] hover:border-[#E5E7EB] hover:bg-white hover:text-[#111827] cursor-pointer"
                      >
                        <CheckIcon className="h-3.5 w-3.5" />
                      </button>
                    )}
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
