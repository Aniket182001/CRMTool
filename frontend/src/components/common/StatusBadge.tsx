import type { CurrentUserPermission, LeadStatus } from '../../types/lead'

interface TokenStyle {
  tone: string
  color: string
  backgroundColor: string
  borderColor: string
}

const STATUS_STYLE_MAP: Record<LeadStatus, TokenStyle> = {
  'New Leads': { tone: 'pink', color: '#BE185D', backgroundColor: '#FDF2F8', borderColor: '#FBCFE8' },
  'Call Back': { tone: 'amber', color: '#B45309', backgroundColor: '#FFFBEB', borderColor: '#FDE68A' },
  Interested: { tone: 'teal', color: '#0F766E', backgroundColor: '#F0FDFA', borderColor: '#99F6E4' },
  Prospects: { tone: 'violet', color: '#6D28D9', backgroundColor: '#F5F3FF', borderColor: '#DDD6FE' },
  Enrolled: { tone: 'emerald', color: '#047857', backgroundColor: '#ECFDF5', borderColor: '#A7F3D0' },
  'Not Interested': { tone: 'slate', color: '#4B5563', backgroundColor: '#F1F5F9', borderColor: '#CBD5E1' },
  'Wrong Number': { tone: 'red', color: '#B91C1C', backgroundColor: '#FEF2F2', borderColor: '#FECACA' },
}

const PERMISSION_STYLE_MAP: Record<CurrentUserPermission, TokenStyle> = {
  ADMIN: { tone: 'blue', color: '#0A66FF', backgroundColor: '#EFF6FF', borderColor: '#BFDBFE' },
  OWNER: { tone: 'emerald', color: '#047857', backgroundColor: '#ECFDF5', borderColor: '#A7F3D0' },
  EDIT: { tone: 'teal', color: '#0F766E', backgroundColor: '#F0FDFA', borderColor: '#99F6E4' },
  VIEW: { tone: 'slate', color: '#4B5563', backgroundColor: '#F1F5F9', borderColor: '#CBD5E1' },
}

export function StatusBadge({
  status,
  compact = false,
}: {
  status: LeadStatus
  compact?: boolean
}) {
  const style = STATUS_STYLE_MAP[status] ?? {
    tone: 'slate',
    color: '#485E66',
    backgroundColor: '#F1F5F9',
    borderColor: '#CBD5E1',
  }

  return (
    <span
      data-badge-tone={style.tone}
      className={`te-badge inline-flex items-center rounded-full border font-medium whitespace-nowrap ${
        compact ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-0.5 text-[12px]'
      }`}
      style={{
        color: style.color,
        backgroundColor: style.backgroundColor,
        borderColor: style.borderColor,
      }}
    >
      {status}
    </span>
  )
}

export function PermissionBadge({ permission }: { permission: CurrentUserPermission | null }) {
  if (!permission) return null
  const style = PERMISSION_STYLE_MAP[permission]
  const label =
    permission === 'ADMIN'
      ? 'Admin Access'
      : permission === 'OWNER'
        ? 'Lead Owner'
        : permission === 'EDIT'
          ? 'Shared (Edit)'
          : 'Shared (View Only)'

  return (
    <span
      data-badge-tone={style.tone}
      className="te-badge inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium whitespace-nowrap"
      style={{
        color: style.color,
        backgroundColor: style.backgroundColor,
        borderColor: style.borderColor,
      }}
    >
      {label}
    </span>
  )
}
