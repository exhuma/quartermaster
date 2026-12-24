import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

vi.mock('@/api', () => ({
  api: { get: vi.fn(), delete: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import KitPane from '@/components/kits/KitPane.vue'
import KitOffer from '@/components/kits/KitOffer.vue'
import type { Offer } from '@/types/offer'

const sections = [
  { id: 'core', title: 'Core' },
  { id: 'tools', title: 'Tools' },
]
/** The version agents get, and the offer of the kit if there is one. */
let latest = 'v1'
let offer: Offer | null = null
let domains: string[] = []
let editable = true
let editableHere = true
let source = { kind: 'team', team: 'design', title: 'Design' }

async function open(query = '', name = 'demo') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/kit/:name',
        component: KitPane,
        props: { name, version: '', isPrivate: false },
      },
      {
        path: '/catalog',
        name: 'kits',
        component: KitPane,
        props: { name, version: '', isPrivate: false },
      },
      { path: '/teams/:id', name: 'team', component: { template: '<div />' } },
    ],
  })
  await router.push(`/kit/demo${query}`)
  const wrapper = mount(RouterView, { global: { plugins: [router] } })
  await flushPromises()
  const button = (label: string) =>
    wrapper.findAll('button').find((b) => b.text() === label)
  return { wrapper, button }
}

beforeEach(() => {
  latest = 'v1'
  offer = null
  domains = []
  editable = true
  editableHere = true
  source = { kind: 'team', team: 'design', title: 'Design' }
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.endsWith('/outline')) {
      const version = path.split('/').at(-2)
      return { summary: `Demo ${version}`, version, domains, sections }
    }
    const id = path.split('/sections/')[1]
    if (id) return { id, title: id, gloss: '', body: `# Text of ${id}` }
    return {
      name: 'demo',
      versions: ['v1', 'v2'].slice(0, offer ? 2 : 1),
      latest_version: latest,
      source,
      mandatory: false,
      mandatory_by: [],
      offer,
      editable,
      editable_here: editableHere,
    }
  })
})

describe('KitPane', () => {
  it('opens the first section for reading', async () => {
    const { wrapper } = await open()
    expect(wrapper.find('article h1').text()).toBe('Text of core')
    expect(wrapper.find('textarea').exists()).toBe(false)
  })

  it('opens the section the address names', async () => {
    const { wrapper } = await open('?section=tools')
    expect(wrapper.find('article h1').text()).toBe('Text of tools')
  })

  it('shows the form on request', async () => {
    const { wrapper, button } = await open()
    await button('Edit section')!.trigger('click')
    expect(wrapper.find('textarea').exists()).toBe(true)
    expect(wrapper.find('article').exists()).toBe(false)
  })

  it('names where the kit comes from and links to where it is changed', async () => {
    const { wrapper } = await open()
    const line = wrapper.find('.provenance')
    expect(line.text()).toContain('From Design. Not offered to other teams.')
    expect(line.find('a').text()).toBe('Change in Design')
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

  it('gives a kit of another team no link and says it cannot be changed', async () => {
    editable = false
    editableHere = false
    source = { kind: 'subscribed', team: 'programming', title: 'Programming' }
    const { wrapper } = await open()
    const line = wrapper.find('.provenance')
    expect(line.text()).toContain('From Programming. Subscribed.')
    expect(line.find('a').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('managed in git')
  })

  it('tells of a newer version and shows it after the switch', async () => {
    source = { kind: 'subscribed', team: 'programming', title: 'Programming' }
    offer = {
      address: 'programming/demo',
      team: { id: 'programming', title: 'Programming' },
      description: '',
      since: '2026-12-01',
      latest_version: 'v2',
      subscribers: 1,
      subscribed_by: [{ id: 'design', title: 'Design', version: 'v1' }],
    }
    const { wrapper } = await open('', 'programming/demo')
    expect(wrapper.text()).toContain('v2 is available. Design gets v1.')
    expect(wrapper.find('.summary').text()).toBe('Demo v1')

    latest = 'v2'
    wrapper.findComponent(KitOffer).vm.$emit('subscribed', 'Done.')
    await flushPromises()
    expect(wrapper.find('.summary').text()).toBe('Demo v2')
    expect(api.get).toHaveBeenCalledWith(
      '/api/kits/layers/programming/demo/versions/v2/sections/core'
    )
  })

  it('deletes the kit under the address of its team, not its bare name', async () => {
    const { wrapper } = await open('', 'design/demo')
    await wrapper
      .findAll('button')
      .find((b) => b.text() === 'More')!
      .trigger('click')
    await flushPromises()
    const item = [...document.querySelectorAll('.v-list-item')].find((i) =>
      i.textContent?.includes('Delete kit')
    ) as HTMLElement
    item.click()
    await flushPromises()
    const confirm = [...document.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === 'Delete'
    )!
    confirm.click()
    await flushPromises()
    expect(api.delete).toHaveBeenCalledWith('/api/kits/layers/design/demo')
  })

  it.each([
    ['the user may not change it', () => (editable = false)],
    ['it cannot be changed here', () => (editableHere = false)],
  ])('offers no changes when %s', async (_reason, arrange) => {
    arrange()
    const { wrapper, button } = await open()
    expect(wrapper.text()).toContain('read-only')
    expect(button('Edit section')).toBeUndefined()
    expect(button('Add section')).toBeUndefined()
  })
})
