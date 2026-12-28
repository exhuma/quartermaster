import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createRouter, createMemoryHistory } from 'vue-router'

vi.mock('@/composables/useAuth', () => ({ useAuth: vi.fn() }))
vi.mock('@/composables/useMe')
vi.mock('@/composables/useTeams', () => ({ useTeams: vi.fn() }))
vi.mock('@/composables/useLoading')
// BuildMeta pulls in build-time env; stub it to an empty shell.
vi.mock('@/components/BuildMeta.vue', () => ({
  default: { name: 'BuildMeta', template: '<div />' },
}))

import App from '@/App.vue'
import { useAuth } from '@/composables/useAuth'
import { useMe } from '@/composables/useMe'
import { useTeams } from '@/composables/useTeams'
import { useLoading } from '@/composables/useLoading'

const stub = { template: '<div>the page</div>' }
const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    'kits',
    'teams',
    'company-catalog',
    'spaces',
    'prompts',
    'metrics',
    'connect',
    'admin-app-tokens',
    'changelog',
    'team/:id',
  ].map((path) => ({
    path: `/${path}`,
    name: path.split('/')[0],
    component: stub,
    meta: { requiresAuth: path !== 'changelog' },
  })),
})

function mockAuth(isAuthenticated: boolean, state: object = {}) {
  vi.mocked(useAuth).mockReturnValue({
    authError: ref(null),
    checked: ref(true),
    error: ref(null),
    fixedUser: ref(false),
    isAuthenticated: ref(isAuthenticated),
    displayName: ref('Ada Lovelace'),
    restoreSession: vi.fn(),
    signIn: vi.fn(),
    signOut: vi.fn(),
    ...state,
  } as unknown as ReturnType<typeof useAuth>)
}

function mockMe(isAdmin: boolean) {
  vi.mocked(useMe).mockReturnValue({
    isAdmin: ref(isAdmin),
  } as unknown as ReturnType<typeof useMe>)
}

function mockTeams(...ids: string[]) {
  vi.mocked(useTeams).mockReturnValue({
    teams: ref(ids.map((id) => ({ id }))),
    fetchTeams: vi.fn(),
  } as unknown as ReturnType<typeof useTeams>)
}

beforeEach(() => {
  mockTeams()
  vi.mocked(useLoading).mockReturnValue({
    isLoading: ref(false),
  } as unknown as ReturnType<typeof useLoading>)
})

async function mountApp(path = '/kits') {
  await router.push(path)
  const wrapper = mount(App, {
    global: { plugins: [router] },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}

// Without the hidden copies that OverflowNav measures.
function navLinks(wrapper: Awaited<ReturnType<typeof mountApp>>) {
  return wrapper
    .findAll('.app-nav a')
    .filter((link) => !link.element.closest('[inert]'))
}

describe('App shell', () => {
  it('shows the Quartermaster brand linking home', async () => {
    mockAuth(false)
    mockMe(false)
    const wrapper = await mountApp()
    const brand = wrapper.find('a.brand')
    expect(brand.exists()).toBe(true)
    expect(brand.text()).toContain('Quartermaster')
    expect(brand.attributes('href')).toBe('/')
    wrapper.unmount()
  })

  const outage = { kind: 'unavailable', text: 'try again later' }
  it.each([
    ['nothing yet', { checked: ref(false) }, 'Checking your session', false],
    ['nobody', {}, 'Sign in to Quartermaster', true],
    ['an outage', { error: ref(outage) }, 'Sign-in is not available', false],
    ['a refused session', { authError: ref('refused') }, 'refused', true],
  ])('shows no page but the state for %s', async (_, state, text, signIn) => {
    mockAuth(false, state)
    mockMe(false)
    const wrapper = await mountApp()
    expect(wrapper.find('.app-nav').exists()).toBe(false)
    expect(wrapper.find('main').text().replace(/\s+/g, ' ')).toContain(text)
    expect(wrapper.text()).not.toContain('the page')
    expect(wrapper.find('header').text().includes('Sign in')).toBe(signIn)
    wrapper.unmount()
  })

  it('shows the changelog to everybody', async () => {
    mockAuth(false)
    mockMe(false)
    const wrapper = await mountApp('/changelog')
    expect(wrapper.find('main').text()).toBe('the page')
    wrapper.unmount()
  })

  it.each([
    [false, true],
    [true, false],
  ])(
    'with a fixed user (%s) offers to sign out: %s',
    async (fixedUser, offered) => {
      mockAuth(true, { fixedUser: ref(fixedUser) })
      mockMe(true)
      const wrapper = await mountApp()
      expect(wrapper.find('main').text()).toBe('the page')
      await wrapper.findAll('header button').at(-1)!.trigger('click')
      expect(document.body.textContent).toContain('System colours')
      expect(document.body.textContent?.includes('Sign out')).toBe(offered)
      wrapper.unmount()
    }
  )

  it('shows the main pages when signed in, and all app tokens to admins only', async () => {
    const pages = async () => {
      const wrapper = await mountApp()
      const titles = navLinks(wrapper).map((a) => a.text())
      wrapper.unmount()
      return titles
    }
    mockAuth(true)
    mockMe(false)
    expect(await pages()).toEqual([
      'Kits',
      'Spaces',
      'Prompts',
      'Metrics',
      'Connect',
    ])
    mockMe(true)
    expect(await pages()).toContain('App tokens')
  })

  it.each([
    [[], false, null],
    [['design'], false, '/team/design'],
    [['design', 'events'], false, '/teams'],
    [[], true, '/company-catalog'],
    [['design'], true, '/teams'],
  ])(
    'leads members of %j (admin: %s) to their catalogs',
    async (ids, admin, href) => {
      mockAuth(true)
      mockMe(admin)
      mockTeams(...ids)
      const wrapper = await mountApp()
      const entry = navLinks(wrapper).find((a) => a.text() === 'Teams')
      expect(entry?.attributes('href') ?? null).toBe(href)
      wrapper.unmount()
    }
  )
})
