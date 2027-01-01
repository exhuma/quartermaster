import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', async (original) => ({
  ...(await original<typeof import('@/api')>()),
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
}))

import { api } from '@/api'
import RunnersSection from '@/components/spaces/RunnersSection.vue'
import type { Runner } from '@/types/source'

function runner(id: string, more: Partial<Runner> = {}): Runner {
  return {
    id,
    name: id,
    shared: false,
    built_in: false,
    online: false,
    created_at: '2026-12-01T10:00:00Z',
    last_seen_at: null,
    adapters: [],
    hosts: [],
    folders: [],
    credentials: [],
    ...more,
  }
}

async function show(space: string | null) {
  vi.mocked(api.get).mockResolvedValue([
    runner('built-in', {
      shared: true,
      built_in: true,
      online: true,
      adapters: ['git', 'folder'],
      hosts: ['git.example.com'],
      folders: ['kits'],
    }),
    ...(space ? [runner('cellar')] : []),
  ])
  const wrapper = mount(RunnersSection, {
    props: { space, note: 'They read the sources.' },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}

const button = (label: string) =>
  [...document.querySelectorAll('button')].find(
    (b) => (b.getAttribute('aria-label') ?? b.textContent?.trim()) === label
  )

async function press(label: string) {
  button(label)!.click()
  await flushPromises()
}

beforeEach(() => vi.clearAllMocks())
enableAutoUnmount(afterEach)
afterEach(() => {
  document.body.innerHTML = ''
})

describe('RunnersSection', () => {
  it('lets a space delete its own runners, not the shared ones', async () => {
    const wrapper = await show('crew')
    expect(wrapper.text()).toContain(
      'reads servers: git.example.com · folders: kits'
    )
    expect(wrapper.text()).toContain('has never connected')
    expect(button('Delete the runner built-in')).toBeUndefined()
    await press('Delete the runner cellar')
    await press('Delete')
    expect(api.delete).toHaveBeenCalledWith('/api/spaces/crew/runners/cellar')
  })

  it('lets admins delete the shared runners', async () => {
    await show(null)
    expect(api.get).toHaveBeenCalledWith('/api/shared-runners')
    expect(button('Delete the runner built-in')).toBeDefined()
  })

  it('shows how to start a new runner, with its token', async () => {
    const wrapper = await show('crew')
    await press('New runner')
    const input = document.querySelector<HTMLInputElement>('.v-dialog input')!
    input.value = ' attic '
    input.dispatchEvent(new Event('input'))
    await flushPromises()
    vi.mocked(api.post).mockResolvedValue({
      ...runner('attic'),
      token: 'run_secret',
    })
    await press('Create runner')
    expect(api.post).toHaveBeenCalledWith('/api/spaces/crew/runners', {
      name: 'attic',
    })
    const command = wrapper.find('pre').text()
    expect(command).toContain('PURVEYOR_RUNNER_TOKEN=run_secret')
    expect(command).toContain(
      `PURVEYOR_RUNNER_SERVER=${window.location.origin}/api/runner`
    )
    // Without its configuration, a runner reads nothing.
    expect(command).toContain('--config /etc/purveyor/runner.toml')
  })
})
