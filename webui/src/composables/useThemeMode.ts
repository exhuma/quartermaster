// Colour-scheme preference: follow the operating system (default), or an
// explicit choice kept in localStorage. Vuetify's own 'system' theme follows
// the operating system live.

import { computed } from 'vue'
import { useTheme } from 'vuetify'

export type ThemeMode = 'system' | 'light' | 'dark'

export const THEME_STORAGE_KEY = 'qm-theme-mode'

/** Return the stored preference, or 'system' when there is none. */
export function storedThemeMode(): ThemeMode {
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY)
    return stored === 'light' || stored === 'dark' ? stored : 'system'
  } catch {
    return 'system' // localStorage may throw in privacy mode.
  }
}

export function useThemeMode() {
  const theme = useTheme()
  const mode = computed<ThemeMode>(() =>
    theme.isSystem.value ? 'system' : (theme.name.value as ThemeMode)
  )

  function setMode(next: ThemeMode): void {
    void theme.change(next)
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next)
    } catch {
      // Not stored: the choice lasts until the page is reloaded.
    }
  }

  return { mode, setMode }
}
