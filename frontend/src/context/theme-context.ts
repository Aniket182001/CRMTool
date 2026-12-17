import { createContext, useContext } from 'react'
import { CRM_THEMES, DEFAULT_THEME_ID, getThemeDefinition, type ThemeDefinition, type ThemeId } from '../themes/themes'

export interface ThemeContextValue {
  themeId: ThemeId
  activeTheme: ThemeDefinition
  themes: ReadonlyArray<ThemeDefinition>
  setThemeId: (next: ThemeId) => void
}

export const ThemeContext = createContext<ThemeContextValue>({
  themeId: DEFAULT_THEME_ID,
  activeTheme: getThemeDefinition(DEFAULT_THEME_ID),
  themes: CRM_THEMES,
  setThemeId: () => {},
})

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext)
}
