import { type ReactNode, useCallback, useEffect, useMemo, useState } from 'react'
import {
  CRM_THEMES,
  DEFAULT_THEME_ID,
  THEME_STORAGE_KEY,
  getThemeDefinition,
  isValidThemeId,
  type ThemeId,
} from '../themes/themes'
import { ThemeContext } from './theme-context'

function readStoredThemeId(): ThemeId {
  if (typeof window === 'undefined') return DEFAULT_THEME_ID
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY)
    return isValidThemeId(stored) ? stored : DEFAULT_THEME_ID
  } catch {
    return DEFAULT_THEME_ID
  }
}

function applyThemeToDocument(themeId: ThemeId): void {
  if (typeof document === 'undefined') return
  const theme = getThemeDefinition(themeId)
  document.documentElement.dataset.theme = theme.id
  const colorSchemeMeta = document.querySelector('meta[name="color-scheme"]')
  if (colorSchemeMeta) {
    colorSchemeMeta.setAttribute('content', theme.colorScheme)
  }
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [themeId, setThemeIdState] = useState<ThemeId>(readStoredThemeId)

  useEffect(() => {
    applyThemeToDocument(themeId)
  }, [themeId])

  useEffect(() => {
    function handleStorage(event: StorageEvent) {
      if (event.key !== THEME_STORAGE_KEY) return
      const next = isValidThemeId(event.newValue) ? event.newValue : DEFAULT_THEME_ID
      setThemeIdState(next)
    }

    window.addEventListener('storage', handleStorage)
    return () => window.removeEventListener('storage', handleStorage)
  }, [])

  const setThemeId = useCallback((next: ThemeId) => {
    const normalized = isValidThemeId(next) ? next : DEFAULT_THEME_ID
    setThemeIdState(normalized)
    applyThemeToDocument(normalized)
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, normalized)
    } catch {
      // Ignore storage failures when site data is restricted
    }
  }, [])

  const value = useMemo(
    () => ({
      themeId,
      activeTheme: getThemeDefinition(themeId),
      themes: CRM_THEMES,
      setThemeId,
    }),
    [themeId, setThemeId],
  )

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}
