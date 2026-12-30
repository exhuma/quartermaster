import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', async (original) => ({
  ...(await original<typeof import('@/api')>()),
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
}))

import { api } from '@/api'
import SourcesSection from '@/components/spaces/SourcesSection.vue'
import type { Source } from '@/types/source'
import type { Space } from '@/types/space'

const space = { slug: 'crew', name: 'Crew' } as Space

function source(id: string, more: Partial<Source> = {}): Source {
  return {
    id,
    name: `Kits ${id}`,
    adapter: 'git',
    settings: { url: `https://git.example.com/${id}.git` },
    credential: { kind: 'none', name: null },
    runner_id: null,
    interval_seconds: 300,
    activity: 'idle',
    waiting_for_runner: false,
    last_sync_at: '2026-12-01T10:00:00Z',
    last_success_at: '2026-12-01T10:00:00Z',
    last_status: 'succeeded',
    problems: [],
    files: 3,
    ...more,
  }
}

async function show(...sources: Source[]) {
  vi.mocked(api.get).mockResolvedValue(sources)
  const wrapper = mount(SourcesSection, {
    props: { space },
    attachTo: document.body,
  })
  await flushPromises()
  return wrapper
}

/** Open the menu of a source and choose an entry. */
async function choose(name: string, entry: string) {
  const menu = document.querySelector<HTMLElement>(
    `[aria-label="Change ${name}"]`
  )
  menu!.click()
  await flushPromises()
  // The menus that were open before are still in the page, before this one.
  const item = [...document.querySelectorAll<HTMLElement>('.v-list-item')]
    .reverse()
    .find((element) => element.textContent?.trim() === entry)
  expect(item, entry).toBeDefined()
  item!.click()
  await flushPromises()
}

beforeEach(() => vi.clearAllMocks())
enableAutoUnmount(afterEach)
afterEach(() => {
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('SourcesSection', () => {
  it('says what went wrong and what stays when a source cannot be read', async () => {
    const wrapper = await show(
      source('a', {
        last_status: 'failed',
        problems: [
          { code: 'x', subject: 'kits.git', message: 'Access was denied.' },
        ],
      })
    )
    expect(wrapper.text()).toContain('Could not be read')
    expect(wrapper.text()).toMatch(/The 3 files of .+ stay\./)
    expect(wrapper.text()).toContain('Access was denied.')
    expect(wrapper.find('details').attributes('open')).toBeDefined()
  })

  it('follows a sync until its result is there, then asks no more', async () => {
    vi.useFakeTimers()
    const wrapper = await show(source('a', { activity: 'running' }))
    expect(wrapper.text()).toContain('Being read now')

    vi.mocked(api.get).mockRejectedValueOnce(new Error('offline'))
    await vi.advanceTimersByTimeAsync(3000)
    vi.mocked(api.get).mockResolvedValue([source('a', { files: 7 })])
    await vi.advanceTimersByTimeAsync(3000)
    expect(wrapper.text()).toContain('7 files')
    expect(wrapper.text()).not.toContain('Being read now')

    await vi.advanceTimersByTimeAsync(30_000)
    expect(api.get).toHaveBeenCalledTimes(3)
  })

  it('reads, moves and removes a source', async () => {
    await show(source('a'), source('b'), source('c'))
    await choose('Kits a', 'Read now')
    expect(api.post).toHaveBeenCalledWith('/api/spaces/crew/sources/a/syncs')

    await choose('Kits c', 'Move up')
    expect(api.put).toHaveBeenCalledWith('/api/spaces/crew/source-order', {
      order: ['a', 'c', 'b'],
    })

    await choose('Kits b', 'Remove')
    expect(api.delete).not.toHaveBeenCalled()
    const confirm = [...document.querySelectorAll('button')].find(
      (button) => button.textContent?.trim() === 'Remove'
    )
    confirm!.click()
    await flushPromises()
    expect(api.delete).toHaveBeenCalledWith('/api/spaces/crew/sources/b')
  })

  it('changes the settings of a source', async () => {
    await show(source('a'))
    await choose('Kits a', 'Settings')
    const save = [...document.querySelectorAll('button')].find(
      (button) => button.textContent?.trim() === 'Save and read'
    )
    save!.click()
    await flushPromises()
    expect(api.put).toHaveBeenCalledWith(
      '/api/spaces/crew/sources/a',
      expect.objectContaining({ name: 'Kits a', credential: { kind: 'none' } })
    )
  })
})
