interface IconProps {
  className?: string
}

export function SearchIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <circle cx="9" cy="9" r="6" />
      <path d="M13.5 13.5L17 17" strokeLinecap="round" />
    </svg>
  )
}

export function ClockAlertIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <circle cx="10" cy="10" r="7.5" />
      <path d="M10 6V10L12.5 11.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function ArchiveIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <rect x="2.5" y="3.5" width="15" height="3.5" rx="1" />
      <path d="M4 7V15.5C4 16.05 4.45 16.5 5 16.5H15C15.55 16.5 16 16.05 16 15.5V7" />
      <path d="M8.5 10.5H11.5" strokeLinecap="round" />
    </svg>
  )
}

export function LayersIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M10 3L3 6.5L10 10L17 6.5L10 3Z" strokeLinejoin="round" />
      <path d="M3 10L10 13.5L17 10" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M3 13.5L10 17L17 13.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function ChevronLeftIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M12.5 5L7.5 10L12.5 15" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function ChevronRightIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M7.5 5L12.5 10L7.5 15" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function RefreshIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M16.5 10A6.5 6.5 0 1 1 14.6 5.4" strokeLinecap="round" />
      <path d="M16.5 3.5V6.5H13.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function LockIcon({ className = 'w-3.5 h-3.5' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <rect x="4" y="9" width="12" height="8" rx="1.5" />
      <path d="M7 9V6.5A3 3 0 0 1 13 6.5V9" strokeLinecap="round" />
    </svg>
  )
}

export function PlusIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      <path d="M10 4.5V15.5M4.5 10H15.5" strokeLinecap="round" />
    </svg>
  )
}

export function CloseIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      <path d="M5.5 5.5L14.5 14.5M14.5 5.5L5.5 14.5" strokeLinecap="round" />
    </svg>
  )
}

export function ChevronDownIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      <path d="M5.5 7.5L10 12L14.5 7.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function EditIcon({ className = 'w-3.5 h-3.5' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M13.5 3.5L16.5 6.5L7 16H4V13L13.5 3.5Z" strokeLinejoin="round" />
    </svg>
  )
}

export function ShareIcon({ className = 'w-3.5 h-3.5' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <circle cx="14.5" cy="4.5" r="2" />
      <circle cx="5.5" cy="10" r="2" />
      <circle cx="14.5" cy="15.5" r="2" />
      <path d="M7.3 9L12.7 5.5M7.3 11L12.7 14.5" strokeLinecap="round" />
    </svg>
  )
}

export function TransferIcon({ className = 'w-3.5 h-3.5' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M4 7H15M15 7L12 4M15 7L12 10" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M16 13H5M5 13L8 10M5 13L8 16" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function TrashIcon({ className = 'w-3.5 h-3.5' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M4 5.5H16M8 3.5H12M6 5.5V16C6 16.55 6.45 17 7 17H13C13.55 17 14 16.55 14 16V5.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function CommentIcon({ className = 'w-3.5 h-3.5' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M4 4.5H16C16.55 4.5 17 4.95 17 5.5V13C17 13.55 16.55 14 16 14H8.5L4.5 17V14H4C3.45 14 3 13.55 3 13V5.5C3 4.95 3.45 4.5 4 4.5Z" strokeLinejoin="round" />
    </svg>
  )
}

export function ActivityIcon({ className = 'w-3.5 h-3.5' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M3.5 10H6.5L8.5 5L11.5 15L13.5 10H16.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function RestoreIcon({ className = 'w-3.5 h-3.5' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M4.5 8.5A6 6 0 1 1 6 14.2" strokeLinecap="round" />
      <path d="M4.5 4.5V8.5H8.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function MenuIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M3.5 5.5H16.5M3.5 10H16.5M3.5 14.5H16.5" strokeLinecap="round" />
    </svg>
  )
}

export function PanelRightIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <rect x="3" y="3.5" width="14" height="13" rx="1.5" />
      <path d="M12.5 3.5V16.5" />
    </svg>
  )
}

export function UserIcon({ className = 'w-5 h-5' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <circle cx="10" cy="6.75" r="3" />
      <path d="M4.25 16.25C4.8 13.45 7.15 11.75 10 11.75C12.85 11.75 15.2 13.45 15.75 16.25" strokeLinecap="round" />
    </svg>
  )
}

export function EyeIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M2.25 10C3.85 6.75 6.65 5 10 5C13.35 5 16.15 6.75 17.75 10C16.15 13.25 13.35 15 10 15C6.65 15 3.85 13.25 2.25 10Z" strokeLinejoin="round" />
      <circle cx="10" cy="10" r="2.25" />
    </svg>
  )
}

export function EyeOffIcon({ className = 'w-4 h-4' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="M3.5 3.5L16.5 16.5" strokeLinecap="round" />
      <path d="M8.3 5.25C8.85 5.08 9.42 5 10 5C13.35 5 16.15 6.75 17.75 10C17.05 11.42 16.08 12.6 14.9 13.48" strokeLinecap="round" />
      <path d="M5.25 6.42C4.02 7.33 3 8.55 2.25 10C3.85 13.25 6.65 15 10 15C11.15 15 12.22 14.78 13.18 14.38" strokeLinecap="round" />
      <path d="M8.45 8.45A2.25 2.25 0 0 0 11.55 11.55" strokeLinecap="round" />
    </svg>
  )
}

export function WhatsAppIcon({ className = 'h-3.5 w-3.5' }: IconProps) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2 22l5.25-1.38c1.45.79 3.08 1.21 4.79 1.21 5.46 0 9.91-4.45 9.91-9.91C21.95 6.45 17.5 2 12.04 2Zm5.78 14.08c-.24.68-1.42 1.3-1.97 1.38-.5.07-1.14.1-1.84-.12-.43-.14-.98-.32-1.69-.63-2.97-1.28-4.91-4.29-5.06-4.49-.15-.2-1.21-1.61-1.21-3.07 0-1.46.76-2.18 1.03-2.48.27-.3.59-.38.79-.38.2 0 .4 0 .57.01.18.01.43-.07.67.51.24.59.84 2.04.91 2.19.07.15.12.32.02.52-.1.2-.15.32-.3.5-.15.17-.31.38-.45.51-.15.15-.3.31-.13.61.17.3.77 1.27 1.65 2.05 1.13 1.01 2.09 1.32 2.39 1.47.3.15.48.13.66-.07.18-.2.75-.87.95-1.17.2-.3.4-.25.67-.15.27.1 1.72.81 2.01.96.3.15.49.22.56.34.08.13.08.72-.16 1.4Z" />
    </svg>
  )
}

export function MailIcon({ className = 'h-3.5 w-3.5' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <rect x="2.75" y="4.5" width="14.5" height="11" rx="1.75" />
      <path d="M3.5 5.5L10 10.5L16.5 5.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function TemplateIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <rect x="3.5" y="3" width="13" height="14" rx="1.75" />
      <path d="M6.5 7H13.5M6.5 10H13.5M6.5 13H10.5" strokeLinecap="round" />
    </svg>
  )
}

export function SendIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path d="M16.5 3.5L9 11" strokeLinecap="round" strokeLinejoin="round" />
      <path
        d="M16.5 3.5L12 16.5L9 11L3.5 8L16.5 3.5Z"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

export function MoonIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path
        d="M15.8 12.6A6.5 6.5 0 0 1 7.4 4.2a6.5 6.5 0 1 0 8.4 8.4Z"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

export function LogOutIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path
        d="M7.5 16.5H4.5C3.95 16.5 3.5 16.05 3.5 15.5V4.5C3.5 3.95 3.95 3.5 4.5 3.5H7.5"
        strokeLinecap="round"
      />
      <path d="M12 6.5L15.5 10L12 13.5M15.5 10H7.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function PaletteIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path
        d="M10 3C6.13 3 3 6.13 3 10c0 3.31 2.48 5.5 5 5.5.85 0 1.3-.53 1.3-1.15 0-.41-.16-.75-.16-1.08 0-.55.44-.97 1-.97h1.41C14.7 12.3 17 10.65 17 8.4 17 5.2 13.9 3 10 3Z"
        strokeLinejoin="round"
      />
      <circle cx="6.75" cy="9.25" r="0.85" fill="currentColor" stroke="none" />
      <circle cx="9.25" cy="6.6" r="0.85" fill="currentColor" stroke="none" />
      <circle cx="12.5" cy="7.2" r="0.85" fill="currentColor" stroke="none" />
    </svg>
  )
}

export function CheckIcon({ className = 'h-3.5 w-3.5' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      aria-hidden="true"
    >
      <path d="M4.5 10.5L8.25 14.25L15.5 6.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function UsersIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <circle cx="7.5" cy="6.5" r="2.75" />
      <path d="M2.75 16c0-2.35 2.13-4 4.75-4s4.75 1.65 4.75 4" strokeLinecap="round" />
      <circle cx="13.75" cy="7.25" r="2.1" />
      <path d="M13.5 12.2c2.1.25 3.75 1.6 3.75 3.8" strokeLinecap="round" />
    </svg>
  )
}

export function BellIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path
        d="M14.75 7.75a4.75 4.75 0 10-9.5 0c0 4.08-1.65 5.45-2.1 5.88a.4.4 0 00.28.69h13.14a.4.4 0 00.28-.69c-.45-.43-2.1-1.8-2.1-5.88z"
        strokeLinejoin="round"
      />
      <path d="M8.1 14.5a2 2 0 003.8 0" strokeLinecap="round" />
    </svg>
  )
}

export function VolumeOnIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path
        d="M3.5 8.1h2.7l3.55-3.1v10l-3.55-3.1H3.5a.75.75 0 01-.75-.75V8.85a.75.75 0 01.75-.75z"
        strokeLinejoin="round"
      />
      <path d="M12.6 7.25a4.1 4.1 0 010 5.5" strokeLinecap="round" />
      <path d="M14.85 5.25a6.85 6.85 0 010 9.5" strokeLinecap="round" />
    </svg>
  )
}

export function VolumeOffIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path
        d="M3.5 8.1h2.7l3.55-3.1v10l-3.55-3.1H3.5a.75.75 0 01-.75-.75V8.85a.75.75 0 01.75-.75z"
        strokeLinejoin="round"
      />
      <path d="M13 7.5l4 5m0-5l-4 5" strokeLinecap="round" />
    </svg>
  )
}

export function UploadIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path d="M10 13V4M10 4L6.75 7.25M10 4l3.25 3.25" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M3.5 13.5v1.75A1.25 1.25 0 004.75 16.5h10.5a1.25 1.25 0 001.25-1.25V13.5" strokeLinecap="round" />
    </svg>
  )
}

export function DownloadIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path d="M10 3.5v9M10 12.5L6.75 9.25M10 12.5l3.25-3.25" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M3.5 13.5v1.75A1.25 1.25 0 004.75 16.5h10.5a1.25 1.25 0 001.25-1.25V13.5" strokeLinecap="round" />
    </svg>
  )
}

export function BarChartIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path d="M3.5 16.5h13" strokeLinecap="round" />
      <rect x="4.5" y="10" width="2.6" height="4.5" rx="0.6" />
      <rect x="8.7" y="6.5" width="2.6" height="8" rx="0.6" />
      <rect x="12.9" y="4" width="2.6" height="10.5" rx="0.6" />
    </svg>
  )
}

export function FilterIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path
        d="M3.5 5h13l-4.75 5.4v4.1l-3.5 1.75V10.4L3.5 5z"
        strokeLinejoin="round"
      />
    </svg>
  )
}

export function CalendarIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <rect x="3.25" y="4.5" width="13.5" height="12" rx="1.75" />
      <path d="M6.75 3v2.75M13.25 3v2.75M3.25 8.25h13.5" strokeLinecap="round" />
    </svg>
  )
}

export function FileTextIcon({ className = 'h-4 w-4' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <path
        d="M5.5 3.25h6.25L15.25 6.75v9.75a1.25 1.25 0 01-1.25 1.25H5.5a1.25 1.25 0 01-1.25-1.25v-12A1.25 1.25 0 015.5 3.25z"
        strokeLinejoin="round"
      />
      <path d="M11.5 3.25V7h3.75M7 10.25h6M7 13h6M7 15.5h3.75" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function InfoIcon({ className = 'h-3.5 w-3.5' }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      aria-hidden="true"
    >
      <circle cx="10" cy="10" r="7.25" />
      <path d="M10 9.25v4.5M10 6.5h.01" strokeLinecap="round" />
    </svg>
  )
}
