import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { mount } from '@vue/test-utils'
import { createRouter, createMemoryHistory } from 'vue-router'

vi.mock('@/composables/useAuth')
vi.mock('@/composables/useMe')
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
import { useLoading } from '@/composables/useLoading'

const stub = { template: '<div />' }
const router = createRouter({
  history: createMemoryHistory(),
  routes: [
    'kits',
    'prompts',
    'metrics',
    'connect',
    'admin-app-tokens',
    'changelog',
  ].map((name) => ({ path: `/${name}`, name, component: stub })),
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

beforeEach(() => {
  vi.mocked(useLoading).mockReturnValue({
    isLoading: ref(false),
  } as unknown as ReturnType<typeof useLoading>)
})

async function mountApp() {
  router.push('/kits')
  await router.isReady()
  return mount(App, {
    global: { plugins: [router] },
    attachTo: document.body,
  })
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
      const titles = wrapper.findAll('.app-nav a').map((a) => a.text())
      wrapper.unmount()
      return titles
    }
    mockAuth(true)
    mockMe(false)
    expect(await pages()).toEqual(['Kits', 'Prompts', 'Metrics', 'Connect'])
    mockMe(true)
    expect(await pages()).toContain('App tokens')
  })
})
