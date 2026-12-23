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
import OfferRow from '@/components/offers/OfferRow.vue'
import { useTeams } from '@/composables/useTeams'
import type { KitInfo } from '@/types/kit'
import type { Offer } from '@/types/offer'
import type { OwnTeam } from '@/types/team'

const stub = { template: '<div />' }
const events = { kind: 'team', team: 'events', title: 'Events' }
const everyone = { scope: 'company-wide', team: null, title: null }
const suggestions = {
  confidence: 'medium',
  kits: [
    {
      name: 'best',
      description: '',
      delivery: 'inlined',
      mandatory: false,
      only_for: [],
      reason: { task_match: true, mandatory_by: [] },
      source: events,
    },
    {
      name: 'mine',
      description: '',
      delivery: 'listed',
      mandatory: false,
      only_for: [],
      reason: { task_match: true, mandatory_by: [] },
      source: { kind: 'private', team: null, title: null },
    },
    {
      name: 'rules',
      description: '',
      delivery: 'mandatory',
      mandatory: true,
      only_for: [],
      reason: { task_match: false, mandatory_by: [everyone] },
      source: { kind: 'company-wide', team: null, title: null },
    },
  ],
  offers: [] as Offer[],
  context: { state: 'none', matched: [], left_out: [] },
}

function offer(
  address: string,
  ...subscribed_by: Offer['subscribed_by']
): Offer {
  const id = address.split('/')[0]
  return {
    address,
    team: { id, title: id },
    description: '',
    since: '2026-12-01',
    latest_version: 'v1',
    subscribers: 2,
    subscribed_by,
  }
}
const overview = {
  resolve_health: { total_calls: 3 },
  kit_selection: [
    { kit: 'a', offered: 3, fetched: 1, fetched_unoffered: 0 },
    { kit: 'b', offered: 1, fetched: 5, fetched_unoffered: 2 },
    { kit: 'c', offered: 0, fetched: 0, fetched_unoffered: 0 },
  ],
}

async function open(address: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/catalog', name: 'kits', component: stub },
      { path: '/offers', name: 'offers', component: stub },
      { path: '/kit/:name', name: 'kit', component: stub },
      { path: '/private-kit/:name', name: 'private-kit', component: stub },
    ],
  })
  await router.push(address)
  const wrapper = mount(KitFinder, {
    props: { kits: [{ name: 'mine', private: true } as KitInfo] },
    global: { plugins: [router] },
  })
  await flushPromises()
  const links = () => wrapper.findAll('li a').map((a) => a.attributes('href'))
  return { wrapper, links }
}

function serve(offers: Offer[]): void {
  vi.mocked(api.get).mockImplementation(async (path: string) =>
    path === '/api/offers' ? offers : overview
  )
}

beforeEach(() => {
  useKitFinder().context.value = ''
  useTeams().teams.value = []
  serve([])
  vi.mocked(api.post).mockResolvedValue(suggestions)
})

describe('KitFinder', () => {
  it('shows the use of the kits until a task is entered', async () => {
    const { wrapper, links } = await open('/catalog')
    expect(links()).toEqual(['/kit/b', '/kit/a', '/kit/b', '/kit/c'])

    await wrapper.find('input').setValue('add login')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(api.post).toHaveBeenLastCalledWith('/api/kit-suggestions', {
      task: 'add login',
    })
    expect(links()).toEqual(['/kit/best', '/private-kit/mine', '/kit/rules'])
  })

  it('says why and from where, per kit', async () => {
    const { wrapper } = await open('/catalog?task=add+login')
    const lines = wrapper.findAll('li').map((li) => li.text())
    expect(lines[0]).toContain('Matches the task. From Events.')
    expect(lines[2]).toContain('Mandatory for everyone. Company-wide.')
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

  it('shows new offers of other teams the user does not have yet', async () => {
    useTeams().teams.value = [{ id: 'events', title: 'Events' } as OwnTeam]
    serve([
      offer('design/ux'),
      offer('events/stage'),
      offer('legal/terms', { id: 'events', title: 'Events', version: 'v1' }),
    ])
    const { wrapper } = await open('/catalog')
    const lines = wrapper.findAll('.offers li').map((li) => li.text())
    expect(lines).toEqual(['design/ux2 teams subscribe'])
  })

  it('lists fitting offers apart and asks again after a subscription', async () => {
    vi.mocked(api.post).mockResolvedValueOnce({
      ...suggestions,
      kits: [],
      offers: [offer('design/ux')],
    })
    const { wrapper, links } = await open('/catalog?task=lay+out')
    expect(wrapper.text()).toContain('No kit fits this task.')
    expect(wrapper.find('.offers').text()).toContain('not subscribed')
    expect(links()).toEqual(['/kit/design%2Fux'])

    wrapper.findComponent(OfferRow).vm.$emit('subscribed', 'Done.')
    await flushPromises()
    expect(wrapper.find('.offers').exists()).toBe(false)
    expect(links()).toContain('/kit/best')
  })

  it('shows no figures when there are none', async () => {
    vi.mocked(api.get).mockRejectedValue(new Error('off'))
    const { wrapper } = await open('/catalog')
    expect(wrapper.text()).not.toContain('off')
    expect(wrapper.find('li').exists()).toBe(false)
  })
})
