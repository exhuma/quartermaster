// Runs before every test file: Vuetify for every mounted component, and the
// browser features it needs that jsdom lacks.
import { config } from '@vue/test-utils'
import { vi } from 'vitest'

vi.stubGlobal('matchMedia', (media: string) =>
  Object.assign(new EventTarget(), { matches: false, media })
)
vi.stubGlobal('visualViewport', new EventTarget())
vi.stubGlobal(
  'ResizeObserver',
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
)

// Imported late, because it reads matchMedia at once.
const { default: vuetify } = await import('@/plugins/vuetify')
config.global.plugins = [vuetify]
