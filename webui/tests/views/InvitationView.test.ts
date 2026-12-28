import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

vi.mock('@/api', async (original) => ({
  ...(await original<typeof import('@/api')>()),
  api: { get: vi.fn(), post: vi.fn() },
}))

import { api, ApiError } from '@/api'
import { keepInvitation, useInvitation } from '@/composables/useInvitation'
import type { Permission } from '@/types/space'
import InvitationView from '@/views/InvitationView.vue'

const page = { template: '<div />' }

/** Open the link of an invitation to `crew`, as somebody who has *held*. */
async function open(offered: Permission[], held: Permission[] = []) {
  vi.mocked(api.get).mockResolvedValue(
    held.length ? [{ slug: 'crew', name: 'Crew', permissions: held }] : []
  )
  vi.mocked(api.post).mockResolvedValue({
    slug: 'crew',
    name: 'Crew',
    description: 'Kits for the kitchen',
    permissions: offered,
    expires_at: '2026-12-31T00:00:00Z',
  })
  keepInvitation('inv_secret')
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: page },
      { path: '/spaces/:slug', name: 'space', component: page },
    ],
  })
  const wrapper = mount(InvitationView, { global: { plugins: [router] } })
  await flushPromises()
  const text = () => wrapper.text().replace(/\s+/g, ' ')
  const press = async (label: string) => {
    const button = wrapper.findAll('button').find((b) => b.text() === label)
    await button!.trigger('click')
    await flushPromises()
  }
  return { router, text, press }
}

beforeEach(() => vi.clearAllMocks())
enableAutoUnmount(afterEach)

describe('InvitationView', () => {
  it('says that the kits reach the own agents, before anything is accepted', async () => {
    const { router, text, press } = await open(['read'])
    expect(text()).toContain(
      'The kits and prompts of this space reach your agents.'
    )
    expect(text()).not.toContain('You manage the space')
    expect(vi.mocked(api.post).mock.calls).toEqual([
      ['/api/invitation-previews', { token: 'inv_secret' }],
    ])

    await press('Accept')
    expect(api.post).toHaveBeenLastCalledWith('/api/memberships', {
      token: 'inv_secret',
    })
    expect(router.currentRoute.value.path).toBe('/spaces/crew')
    expect(useInvitation().token.value).toBeNull()
  })

  it('says that managing brings no kits', async () => {
    const { text } = await open(['manage'])
    expect(text()).toContain('You manage the space')
    expect(text()).toContain('Its kits do not reach your agents.')
    expect(text()).not.toContain('reach your agents. They are instructions')
  })

  it('names only what is new, and does not use up an invitation for nothing', async () => {
    const more = await open(['manage', 'read'], ['read'])
    expect(more.text()).toContain('You manage the space')
    expect(more.text()).not.toContain('They are instructions')

    const same = await open(['read'], ['manage', 'read'])
    expect(same.text()).toContain('You have everything')
    await same.press('Open the space')
    expect(api.post).not.toHaveBeenCalledWith(
      '/api/memberships',
      expect.anything()
    )
  })

  it('accepts nothing when declined', async () => {
    const { text, press } = await open(['read'])
    await press('Decline')
    expect(text()).toContain('You have not joined')
    expect(api.post).toHaveBeenCalledOnce()
    expect(sessionStorage).toHaveLength(0)
  })

  it('forgets an invitation that the server does not know', async () => {
    const { text, press } = await open(['read'])
    vi.mocked(api.post).mockRejectedValue(new ApiError(404, null))
    await press('Accept')
    expect(text()).toContain('This invitation does not work any more')
    expect(useInvitation().token.value).toBeNull()
  })
})
