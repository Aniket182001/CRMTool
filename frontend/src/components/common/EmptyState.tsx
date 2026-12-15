import type { ReactNode } from 'react'

interface EmptyStateProps {
  title: string
  description: string
  actionLabel?: string
  onAction?: () => void
  icon?: ReactNode
}

export function EmptyState({
  title,
  description,
  actionLabel,
  onAction,
  icon,
}: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center text-center px-5 py-10">
      {icon && (
        <div
          className="mb-3 flex h-10 w-10 items-center justify-center rounded-xl border bg-white shadow-xs"
          style={{
            borderColor: 'var(--te-border-subtle)',
            color: 'var(--te-brand-primary)',
          }}
        >
          {icon}
        </div>
      )}
      <h3
        className="text-[14px] font-semibold"
        style={{ color: 'var(--te-ink-primary)' }}
      >
        {title}
      </h3>
      <p
        className="mt-1 text-[13px] max-w-[240px] leading-relaxed"
        style={{ color: 'var(--te-ink-muted)' }}
      >
        {description}
      </p>
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="te-btn mt-4 rounded-lg border bg-white px-3 py-1.5 text-[12px] font-medium transition-colors hover:bg-[#F7F8FA] cursor-pointer"
          style={{
            borderColor: 'var(--te-border-subtle)',
            color: 'var(--te-ink-ui)',
          }}
        >
          {actionLabel}
        </button>
      )}
    </div>
  )
}
