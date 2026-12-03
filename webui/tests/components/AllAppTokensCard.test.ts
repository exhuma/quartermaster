import { beforeAll, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'

const api = vi.hoisted(() => ({ get: vi.fn(), delete: vi.fn() }))
vi.mock('@/api', () => ({ api }))

import AllAppTokensCard from '@/components/AllAppTokensCard.vue'

beforeAll(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
})

describe('AllAppTokensCard', () => {
  it("lists every user's tokens and revokes the chosen one", async () => {
    api.get.mockResolvedValue([
      { id: 'a1', user: 'guid-1', user_label: 'alice', label: 'laptop' },
    ])
    api.delete.mockResolvedValue(null)
    const vuetify = createVuetify({ components, directives })
    const card = mount(AllAppTokensCard, { global: { plugins: [vuetify] } })
    await flushPromises()
    expect(card.text()).toContain('alice')

    await card
      .findAll('button')
      .find((button) => button.text() === 'Revoke')!
      .trigger('click')
    expect(api.delete).toHaveBeenCalledWith('/api/admin/app-tokens/a1')
  })
})
