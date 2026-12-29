import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

vi.mock('@/api', () => ({
  api: { get: vi.fn(), post: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { useKitFinder } from '@/composables/useKitFinder'
import KitFinder from '@/components/kits/KitFinder.vue'
import { useSpaces } from '@/composables/useSpaces'
import type { Space } from '@/types/space'

const stub = { template: '<div />' }
const entry = (name: string, space: string, address = name) => ({
  name,
  space,
  address,
})
const suggestions = {
  confidence: 'medium',
  kits: [
    {
      ...entry('best', 'events'),
      description: '',
      delivery: 'inlined',
      mandatory: false,
      only_for: [],
      task_match: true,
    },
    {
      ...entry('rules', 'crew', 'crew/rules'),
      description: '',
      delivery: 'listed',
      mandatory: false,
      only_for: [],
      task_match: true,
    },
    {
      ...entry('rules', 'events', 'events/rules'),
      description: '',
      delivery: 'mandatory',
      mandatory: true,
      only_for: [],
      task_match: false,
    },
  ],
  context: { state: 'none', matched: [], left_out: [] },
}

const overview = {
  resolve_health: { total_calls: 3 },
  kit_selection: [
    { ...entry('a', 'crew'), offered: 3, fetched: 1, fetched_unoffered: 0 },
    { ...entry('b', 'crew'), offered: 1, fetched: 5, fetched_unoffered: 2 },
    { ...entry('c', 'crew'), offered: 0, fetched: 0, fetched_unoffered: 0 },
  ],
}

async function open(address: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/catalog', name: 'kits', component: stub },
      { path: '/kit/:space/:name', name: 'kit', component: stub },
    ],
  })
  await router.push(address)
  const wrapper = mount(KitFinder, {
    global: { plugins: [router] },
  })
  await flushPromises()
  const links = () => wrapper.findAll('li a').map((a) => a.attributes('href'))
  return { wrapper, links }
}

beforeEach(() => {
  useKitFinder().context.value = ''
  useSpaces().spaces.value = [{ slug: 'events', name: 'Event team' } as Space]
  vi.mocked(api.get).mockResolvedValue(overview)
  vi.mocked(api.post).mockResolvedValue(suggestions)
})

describe('KitFinder', () => {
  it('shows the use of the kits until a task is entered', async () => {
    const { wrapper, links } = await open('/catalog')
    expect(links()).toEqual([
      '/kit/crew/b',
      '/kit/crew/a',
      '/kit/crew/b',
      '/kit/crew/c',
    ])

    await wrapper.find('input').setValue('add login')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(api.post).toHaveBeenLastCalledWith('/api/kit-suggestions', {
      task: 'add login',
    })
    expect(links()).toEqual([
      '/kit/events/best',
      '/kit/crew/rules',
      '/kit/events/rules',
    ])
  })

  it('says why and from where, per kit, and what agents call it', async () => {
    const { wrapper } = await open('/catalog?task=add+login')
    const lines = wrapper.findAll('li').map((li) => li.text())
    expect(lines[0]).toContain('Matches the task.')
    expect(lines[0]).toContain('From Event team.')
    expect(lines[2]).toContain('events/rules')
    expect(lines[2]).toContain('Mandatory. From Event team.')
  })

  it('sends the context in the body and never in the address', async () => {
    const { wrapper } = await open('/catalog?task=add+login')
    const field = wrapper.findAll('input')[1]
    await field.setValue('Event planning for a design team')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(api.post).toHaveBeenLastCalledWith('/api/kit-suggestions', {
      task: 'add login',
      context: 'Event planning for a design team',
    })
  })

  it.each([
    [
      'what the context left out',
      'applied',
      [{ id: 'software-development', kits: 71, mandatory: 2 }],
      'Left out because of the context: 71 kits for software development, 2 of them mandatory.',
    ],
    [
      'that the context could not be judged',
      'skipped',
      [],
      'All kits were considered, because the context could not be compared yet.',
    ],
  ] as const)('says %s', async (_what, state, left_out, line) => {
    vi.mocked(api.post).mockResolvedValue({
      ...suggestions,
      context: { state, matched: [], left_out },
    })
    const { wrapper } = await open('/catalog?task=add+login')
    await wrapper.findAll('input')[1].setValue('Planning events')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain(line)
  })

  it('says that the agent judges kits the context may not fit', async () => {
    const [best, ...others] = suggestions.kits
    vi.mocked(api.post).mockResolvedValue({
      ...suggestions,
      kits: [{ ...best, only_for: ['software-development'] }, ...others],
      context: { state: 'applied', matched: [], left_out: [] },
    })
    const { wrapper } = await open('/catalog?task=add+login')
    await wrapper.findAll('input')[1].setValue('Newsletters of a software firm')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('.about-context').text()).toBe(
      'It is unclear whether the work is about software development. ' +
        'If it is not, the agent is told to skip the kit made for that.'
    )
  })

  it('warns that other kits may show up when there is no context', async () => {
    const { wrapper } = await open('/catalog?task=add+login')
    expect(wrapper.text()).toContain('kits for other kinds of work may show up')
  })

  it('answers calmly when nothing fits', async () => {
    vi.mocked(api.post).mockResolvedValue({ ...suggestions, kits: [] })
    const { wrapper } = await open('/catalog?task=cake')
    expect(wrapper.text()).toContain('No kit fits this task.')
    expect(wrapper.find('.v-alert').exists()).toBe(false)
  })

  it('answers the task in the address', async () => {
    const { wrapper } = await open('/catalog?task=add+login')
    expect(wrapper.findAll('h2').map((h) => h.text())).toEqual([
      'The agent gets this at once',
      'The agent can open these',
      'Mandatory',
    ])
  })

  it('says when probably no kit fits', async () => {
    vi.mocked(api.post).mockResolvedValue({ ...suggestions, confidence: 'low' })
    const { wrapper } = await open('/catalog?task=cake')
    expect(wrapper.text()).toContain('Probably no kit fits')
  })

  it('shows no figures when there are none', async () => {
    vi.mocked(api.get).mockRejectedValue(new Error('off'))
    const { wrapper } = await open('/catalog')
    expect(wrapper.text()).not.toContain('off')
    expect(wrapper.find('li').exists()).toBe(false)
  })
})
