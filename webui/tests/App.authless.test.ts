import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createRouter, createMemoryHistory } from 'vue-router'

// Auth-less mode: the config module reports authDisabled=true. Preserve the
// module's other exports so unrelated importers keep working.
vi.mock('@/config', async () => {
  const actual = await vi.importActual<typeof import('@/config')>('@/config')
  return { ...actual, authDisabled: true }
})

vi.mock('@/composables/useAuth')
vi.mock('@/composables/useMe')
vi.mock('@/composables/useTeams', () => ({ useTeams: vi.fn() }))
vi.mock('@/composables/useLoading')
vi.mock('@/auth/reauthGuard', () => ({
  authError: ref(null),
  retryAuthentication: vi.fn(),
}))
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
    'company-catalog',
    'prompts',
    'metrics',
    'connect',
    'admin-app-tokens',
    'changelog',
  ].map((name) => ({ path: `/${name}`, name, component: stub })),
})

beforeEach(() => {
  // In auth-less mode useAuth reports an always-authenticated synthetic caller.
  vi.mocked(useAuth).mockReturnValue({
    isAuthenticated: ref(true),
    displayName: ref('local'),
    refresh: vi.fn(),
    login: vi.fn(),
    logout: vi.fn(),
  } as unknown as ReturnType<typeof useAuth>)
  vi.mocked(useMe).mockReturnValue({
    isAdmin: ref(true),
    fetchMe: vi.fn(),
  } as unknown as ReturnType<typeof useMe>)
  vi.mocked(useTeams).mockReturnValue({
    teams: ref([]),
    fetchTeams: vi.fn(),
  } as unknown as ReturnType<typeof useTeams>)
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

describe('App shell in auth-less mode', () => {
  it('renders the full nav but no Sign in / Sign out chrome', async () => {
    const wrapper = await mountApp()
    // Full nav (incl. App tokens, since the synthetic caller is an admin).
    expect(wrapper.find('.app-nav').exists()).toBe(true)
    expect(wrapper.find('.app-nav').text()).toContain('App tokens')
    // The synthetic label shows, but neither auth button is offered.
    expect(wrapper.text()).toContain('local')
    expect(wrapper.text()).not.toContain('Sign in')
    await wrapper.findAll('header button').at(-1)!.trigger('click')
    expect(document.body.textContent).toContain('System colours')
    expect(document.body.textContent).not.toContain('Sign out')
    wrapper.unmount()
  })
})
