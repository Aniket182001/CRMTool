export type ThemeId = 'wooden' | 'classic' | 'graphite' | 'midnight' | 'emerald' | 'royal'

export interface ThemeDefinition {
  id: ThemeId
  name: string
  subtitle: string
  colorScheme: 'light' | 'dark'
  /** Three preview swatches: [header, canvas/pane, primary accent] */
  swatches: readonly [string, string, string]
}

export const THEME_STORAGE_KEY = 'trackedge_theme'
export const DEFAULT_THEME_ID: ThemeId = 'classic'

/**
 * Extensible registry of TrackEdge workspace themes.
 * To add another theme in the future, append its metadata here and add a matching
 * `:root[data-theme="<id>"]` variable block in `src/index.css`.
 */
export const CRM_THEMES: ReadonlyArray<ThemeDefinition> = [
  {
    id: 'wooden',
    name: 'Wooden Desk',
    subtitle: 'Mahogany wood & warm parchment',
    colorScheme: 'light',
    swatches: ['#6B3112', '#FBF0DF', '#E0821D'],
  },
  {
    id: 'classic',
    name: 'Classic Blue',
    subtitle: 'Crisp white & TrackEdge blue',
    colorScheme: 'light',
    swatches: ['#FFFFFF', '#F6F7F8', '#0A66FF'],
  },
  {
    id: 'graphite',
    name: 'Night Charcoal',
    subtitle: 'Matte dark grey for night work',
    colorScheme: 'dark',
    swatches: ['#18181B', '#202024', '#4F7CFF'],
  },
  {
    id: 'midnight',
    name: 'Midnight Dark',
    subtitle: 'Deep slate dark & bright cyan',
    colorScheme: 'dark',
    swatches: ['#111827', '#0B1120', '#38BDF8'],
  },
  {
    id: 'emerald',
    name: 'Forest Sage',
    subtitle: 'Deep pine header & soft sage',
    colorScheme: 'light',
    swatches: ['#064E3B', '#F2F7F4', '#059669'],
  },
  {
    id: 'royal',
    name: 'Royal Indigo',
    subtitle: 'Indigo bar & cool mist surfaces',
    colorScheme: 'light',
    swatches: ['#1E1B4B', '#F5F4FB', '#4F46E5'],
  },
]

const THEME_MAP: Record<ThemeId, ThemeDefinition> = CRM_THEMES.reduce(
  (acc, theme) => {
    acc[theme.id] = theme
    return acc
  },
  {} as Record<ThemeId, ThemeDefinition>,
)

export function isValidThemeId(value: string | null | undefined): value is ThemeId {
  return Boolean(value && value in THEME_MAP)
}

export function getThemeDefinition(themeId: ThemeId): ThemeDefinition {
  return THEME_MAP[themeId] ?? THEME_MAP[DEFAULT_THEME_ID]
}
