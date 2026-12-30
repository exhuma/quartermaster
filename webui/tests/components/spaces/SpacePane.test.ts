import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

vi.mock('@/api', async (original) => ({
  ...(await original<typeof import('@/api')>()),
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
}))
vi.mock('@/composables/useMe')

import { api } from '@/api'
import SpaceContent from '@/components/spaces/SpaceContent.vue'
import SpacePane from '@/components/spaces/SpacePane.vue'
import { useMe } from '@/composables/useMe'
import type { Permission } from '@/types/space'

const page = { template: '<div />' }
const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    { path: '/spaces', name: 'spaces', component: page },
    { path: '/spaces/:slug', name: 'space', component: page },
    { path: '/kit/:space/:name', name: 'kit', component: page },
    { path: '/offers/:space/:name', name: 'offer', component: page },
    { path: '/prompt/:space/:name', name: 'prompt', component: page },
  ],
})

let wrapper: VueWrapper
let answers: Record<string, unknown>

/** Show `crew` to Ada, who has *permissions* there. */
async function show(
  permissions: Permission[],
  isAdmin = false,
  more: Record<string, unknown> = {}
) {
  vi.mocked(useMe).mockReturnValue({
    me: ref({ sub: 'ada', label: 'Ada' }),
    isAdmin: ref(isAdmin),
  } as unknown as ReturnType<typeof useMe>)
  const space = { slug: 'crew', name: 'Crew', description: '', permissions }
  const people = [
    { user_id: 'ada', display_name: 'Ada', permissions },
    { user_id: 'bob', display_name: 'Bob', permissions: ['read'] },
    { user_id: 'eve', display_name: 'Eve', permissions: ['manage'] },
  ]
  answers = {
    '/api/spaces': [space],
    '/api/spaces/crew': space,
    '/api/spaces/crew/members': people,
    '/api/spaces/crew/roles': [
      { role: '*', permissions: ['read'] },
      { role: 'cooks', permissions: ['read'] },
    ],
    '/api/spaces/crew/invitations': [],
    ...more,
  }
  vi.mocked(api.get).mockImplementation(
    async (path) => (answers[path] ?? []) as never
  )
  await router.push('/spaces/crew')
  wrapper = mount(SpacePane, {
    props: { slug: 'crew' },
    global: { plugins: [router] },
    attachTo: document.body,
  })
  await flushPromises()
}

const labels = () =>
  wrapper.findAll('button').map((b) => b.attributes('aria-label') ?? b.text())

/** Click a button of the page or of a dialog, by its label or name. */
async function press(label: string) {
  const button = [...document.querySelectorAll('button')]
    .reverse()
    .find(
      (b) => (b.getAttribute('aria-label') ?? b.textContent?.trim()) === label
    )
  expect(button, label).toBeDefined()
  button!.click()
  await flushPromises()
}

beforeEach(() => vi.clearAllMocks())
afterEach(() => {
  wrapper.unmount()
  document.body.innerHTML = ''
})

describe('SpacePane', () => {
  it('offers readers only to leave, and asks for nothing they may not see', async () => {
    await show(['read'])
    expect(wrapper.text()).toContain('Your agents get the kits and prompts')
    expect(labels()).toEqual(['Leave the space'])
    expect(vi.mocked(api.get).mock.calls.flat()).toEqual([
      '/api/spaces/crew',
      '/api/kits',
      '/api/prompts',
      '/api/spaces/crew/subscriptions',
      '/api/spaces/crew/members',
    ])
  })

  it('shows the kits and prompts of this space only', async () => {
    await show(['read'])
    const kit = (name: string, space: string) => ({
      name,
      space,
      mandatory: name === 'tone',
      error: name === 'torn' ? 'no index' : null,
    })
    answers['/api/kits'] = [
      kit('torn', 'crew'),
      kit('tone', 'crew'),
      kit('elsewhere', 'team'),
    ]
    answers['/api/prompts'] = [kit('review', 'crew')]
    await wrapper.findComponent(SpaceContent).vm.reload()
    const text = wrapper.text()
    expect(text).toContain('tone mandatory')
    expect(text).toContain('torn cannot be loaded: no index')
    expect(text).toContain('review')
    expect(text).not.toContain('elsewhere')
  })

  it('says what other spaces give, and what stopped arriving', async () => {
    const kit = (name: string, more = {}) => ({
      name,
      held: null,
      state: 'available',
      mandatory: false,
      error: null,
      ...more,
    })
    const more = {
      '/api/spaces/crew/subscriptions': [
        {
          provider: 'design',
          provider_name: 'Design',
          everything: true,
          kits: [
            kit('plain'),
            kit('grid', { mandatory: true }),
            kit('tone', { held: 'v2', state: 'version_missing' }),
          ],
        },
        {
          provider: 'gone',
          provider_name: null,
          everything: false,
          kits: [kit('lost', { state: 'not_offered' })],
        },
      ],
    }
    await show(['read'], false, more)
    const text = wrapper.text().replace(/\s+/g, ' ')
    expect(text).toContain('Every kit it offers: 2 now.')
    expect(text).not.toContain('plain')
    expect(text).toContain('grid mandatory')
    expect(text).toContain('tone has no v2 any more')
    expect(text).toContain('This space offers no kits any more')
    expect(labels()).toEqual(['Leave the space'])
    wrapper.unmount()

    await show(['manage'], false, more)
    await press('Unsubscribe from gone')
    await press('Unsubscribe')
    expect(api.delete).toHaveBeenCalledWith(
      '/api/spaces/crew/subscriptions/gone'
    )
  })

  it('shows managers what the space offers and who takes it', async () => {
    await show(['manage'], false, {
      '/api/offers': [
        { space: 'design', space_name: 'Design', kits: [{ name: 'grid' }] },
        { space: 'crew', space_name: 'Crew', kits: [{ name: 'own' }] },
      ],
      '/api/spaces/crew/subscribers': [{ name: 'Events' }, { name: 'Legal' }],
    })
    const section = wrapper.find('[aria-labelledby="space-offers"]')
    expect(section.text()).toContain('own')
    expect(section.text()).not.toContain('grid')
    expect(section.text()).toContain('Events, Legal')
  })

  it('shows managers the linked roles, which only admins change', async () => {
    await show(['manage'])
    expect(wrapper.text()).toContain('are not shown to you.')
    expect(wrapper.text()).toContain('cooks')
    expect(wrapper.text()).toContain('Everybody who can sign in')
    expect(wrapper.text()).toContain('Only an admin who manages this space')
    expect(labels()).toContain('Invite somebody')
    expect(labels()).not.toContain('Link a role')
    expect(labels()).not.toContain('Unlink the role cooks')
    wrapper.unmount()

    await show(['manage'], true)
    expect(labels()).toContain('Link a role')
    await press('Unlink the role cooks')
    await press('Unlink')
    expect(api.delete).toHaveBeenCalledWith('/api/spaces/crew/roles?role=cooks')
  })

  it('shows the link of a new invitation once, with the token after #', async () => {
    await show(['manage'])
    vi.mocked(api.post).mockResolvedValue({ id: '1', token: 'inv_secret' })
    await press('Invite somebody')
    await press('Create link')
    expect(api.post).toHaveBeenCalledWith('/api/spaces/crew/invitations', {
      permissions: ['read'],
      note: '',
    })
    expect(wrapper.text()).toContain(
      `${window.location.origin}/invitation#inv_secret`
    )
  })

  it('takes back what the page offers when managers give up managing', async () => {
    await show(['manage', 'read'])
    vi.mocked(api.put).mockImplementation(async () => {
      answers['/api/spaces/crew'] = {
        ...(answers['/api/spaces/crew'] as object),
        permissions: ['read'],
      }
      return null as never
    })
    await press('Change what Ada may do')
    const boxes = document.querySelectorAll<HTMLInputElement>(
      '.v-dialog input[type="checkbox"]'
    )
    boxes[1].click()
    await flushPromises()
    await press('Save')
    expect(api.put).toHaveBeenCalledWith('/api/spaces/crew/members/ada', {
      permissions: ['read'],
    })
    expect(labels()).toEqual(['Leave the space'])
  })

  it('offers the kits only to members who agreed, and to oneself', async () => {
    await show(['manage'])
    for (const [name, disabled] of [
      ['Eve', [true, false]],
      ['Bob', [false, false]],
      ['Ada', [false, false]],
    ] as const) {
      await press(`Change what ${name} may do`)
      const dialog = [...document.querySelectorAll('.v-dialog')].at(-1)!
      const boxes = [...dialog.querySelectorAll('input')]
      expect(
        boxes.map((box) => box.disabled),
        name
      ).toEqual(disabled)
      expect(dialog.textContent?.includes('Send an invitation'), name).toBe(
        name === 'Eve'
      )
      await press('Cancel')
    }
  })

  it('keeps a member on the list and says why when removing fails', async () => {
    await show(['manage'])
    vi.mocked(api.delete).mockRejectedValue(new Error('not now'))
    await press('Remove Bob')
    await press('Remove')
    expect(wrapper.text()).toContain('Bob')
    expect(wrapper.find('[role="alert"]').text()).toBe('not now')
  })
})
