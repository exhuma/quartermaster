import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createRouter, createMemoryHistory } from 'vue-router'

vi.mock('@/composables/useAuth')
vi.mock('@/composables/useMe')
vi.mock('@/composables/useTeams', () => ({ useTeams: vi.fn() }))
vi.mock('@/composables/useLoading')
// The reauth dialog reads a module-level ref; a null error keeps it closed.
vi.mock('@/auth/reauthGuard', () => ({
  authError: ref(null),
  retryAuthentication: vi.fn(),
}))
// BuildMeta pulls in build-time env; stub it to an empty shell.
vi.mock('@/components/BuildMeta.vue', () => ({
  default: { name: 'BuildMeta', template: '<div />' },
}))

import App from '@/App.vue'
import { useAuth } from '@/composables/useAuth'
import { useMe } from '@/composables/useMe'
import { useTeams } from '@/composables/useTeams'
import { useLoading } from '@/composables/useLoading'

const stub = { template: '<div />' }
const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    'kits',
    'teams',
    'company-catalog',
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
  })),
})

function mockAuth(isAuthenticated: boolean) {
  vi.mocked(useAuth).mockReturnValue({
    isAuthenticated: ref(isAuthenticated),
    displayName: ref('Ada Lovelace'),
    refresh: vi.fn(),
    login: vi.fn(),
    logout: vi.fn(),
  } as unknown as ReturnType<typeof useAuth>)
}

function mockMe(isAdmin: boolean) {
  vi.mocked(useMe).mockReturnValue({
    isAdmin: ref(isAdmin),
    fetchMe: vi.fn(),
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

async function mountApp() {
  router.push('/kits')
  await router.isReady()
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

  it('hides the in-app nav and offers Sign in when anonymous', async () => {
    mockAuth(false)
    mockMe(false)
    const wrapper = await mountApp()
    expect(wrapper.find('.app-nav').exists()).toBe(false)
    expect(wrapper.text()).toContain('Sign in')
    wrapper.unmount()
  })

  it('shows the main pages when signed in, and all app tokens to admins only', async () => {
    const pages = async () => {
      const wrapper = await mountApp()
      const titles = navLinks(wrapper).map((a) => a.text())
      wrapper.unmount()
      return titles
    }
    mockAuth(true)
    mockMe(false)
    expect(await pages()).toEqual(['Kits', 'Prompts', 'Metrics', 'Connect'])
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
