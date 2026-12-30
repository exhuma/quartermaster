import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import KitPane from '@/components/kits/KitPane.vue'

const sections = [
  { id: 'core', title: 'Core' },
  { id: 'tools', title: 'Tools' },
]
let address = 'demo'
let domains: string[] = []
let subscriptions: { space: string; held: string | null }[] = []

async function open(query = '') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/kit/:space/:name',
        component: KitPane,
        props: { space: 'crew', name: 'demo', version: '' },
      },
      { path: '/', name: 'kits', component: { template: '<div />' } },
      {
        path: '/spaces/:slug',
        name: 'space',
        component: { template: '<div />' },
      },
    ],
  })
  await router.push(`/kit/crew/demo${query}`)
  const wrapper = mount(RouterView, { global: { plugins: [router] } })
  await flushPromises()
  return { wrapper }
}

beforeEach(() => {
  address = 'demo'
  domains = []
  subscriptions = []
  vi.mocked(api.get).mockImplementation(async (url: string) => {
    const [path, query] = url.split('?')
    expect(query).toBe('space=crew')
    if (path.endsWith('/outline')) {
      return { summary: 'Demo', version: 'v1', domains, sections }
    }
    const id = path.split('/sections/')[1]
    if (id) return { id, title: id, gloss: '', body: `# Text of ${id}` }
    return {
      name: 'demo',
      space: 'crew',
      address,
      versions: ['v1'],
      latest_version: 'v1',
      mandatory: true,
      subscriptions,
      applicability: {},
    }
  })
})

describe('KitPane', () => {
  it('opens the first section for reading', async () => {
    const { wrapper } = await open()
    expect(wrapper.find('article h1').text()).toBe('Text of core')
  })

  it('opens the section the address names', async () => {
    const { wrapper } = await open('?section=tools')
    expect(wrapper.find('article h1').text()).toBe('Text of tools')
  })

  it('names the space, and what agents call a kit that has a namesake', async () => {
    const line = async () => (await open()).wrapper.find('.origin')
    expect((await line()).find('a').attributes('href')).toBe('/spaces/crew')
    expect((await line()).text()).toContain('Mandatory for everybody')
    expect((await line()).text()).not.toContain('Another space')
    address = 'crew/demo'
    expect((await line()).text()).toContain('agents call this one crew/demo')
  })

  it('names the subscribing spaces instead of a page nobody may open', async () => {
    subscriptions = [
      { space: 'legal', held: 'v1' },
      { space: 'events', held: null },
    ]
    const line = (await open()).wrapper.find('.origin')
    expect(line.find('a').exists()).toBe(false)
    expect(line.text().replace(/\s+/g, ' ')).toContain(
      'From the space crew, by a subscription of legal (held at v1) and events.'
    )
  })

  it.each([
    [[], 'Fits every kind of work.'],
    [
      ['software-development', 'event-planning'],
      'Made for software development and event planning. ' +
        'Agents get it unless their context is about other work.',
    ],
  ])('says which work a kit tagged %j is for', async (tags, text) => {
    domains = tags
    const { wrapper } = await open()
    expect(wrapper.find('.fields').text()).toBe(text)
  })
})
