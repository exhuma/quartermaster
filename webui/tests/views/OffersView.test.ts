import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

vi.mock('@/api', async (original) => ({
  ...(await original<typeof import('@/api')>()),
  api: { get: vi.fn(), put: vi.fn() },
}))

import { api } from '@/api'
import SubscribeDialog from '@/components/spaces/SubscribeDialog.vue'
import type { Permission } from '@/types/space'
import type { Subscription } from '@/types/subscription'
import OffersView from '@/views/OffersView.vue'

const page = { template: '<div />' }
const offered = (name: string, mandatory = false) => ({
  name,
  description: `How to ${name}`,
  versions: ['v1', 'v2'],
  latest_version: 'v2',
  mandatory,
  error: null,
  since: null,
})

let wrapper: VueWrapper
let permissions: Permission[]
let subscriptions: Subscription[]

/** Open *path* as somebody in the space Crew. */
async function open(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/offers', name: 'offers', component: OffersView },
      {
        path: '/offers/:space/:name/:version?',
        name: 'offer',
        component: OffersView,
      },
      { path: '/spaces/:slug', name: 'space', component: page },
    ],
  })
  await router.push(path)
  wrapper = mount(RouterView, {
    global: { plugins: [router] },
    attachTo: document.body,
  })
  await flushPromises()
}

async function press(label: string) {
  const button = [...document.querySelectorAll('button')]
    .reverse()
    .find((b) => b.textContent?.trim() === label)
  expect(button, label).toBeDefined()
  button!.click()
  await flushPromises()
}

const selects = () =>
  wrapper.findComponent(SubscribeDialog).findAllComponents({ name: 'VSelect' })

beforeEach(() => {
  vi.clearAllMocks()
  permissions = ['manage', 'read']
  subscriptions = []
  vi.mocked(api.get).mockImplementation(async (url: string) => {
    const [path, query] = url.split('?')
    if (path === '/api/offers') {
      return [
        {
          space: 'design',
          space_name: 'Design',
          kits: [offered('grid', true), offered('tone')],
        },
      ]
    }
    if (path === '/api/spaces') {
      return [{ slug: 'crew', name: 'Crew', permissions }]
    }
    if (path === '/api/spaces/crew/subscriptions') return subscriptions
    if (!path.startsWith('/api/kits/')) return []
    expect(query).toBe('space=design&offered=true')
    if (path.endsWith('/outline')) {
      return {
        summary: 'Tone',
        version: 'v2',
        domains: [],
        sections: [{ id: 'core', title: 'Core' }],
      }
    }
    if (path.includes('/sections/'))
      return { id: 'core', body: 'Speak softly.' }
    return { ...offered('tone'), space: 'design', address: 'tone' }
  })
})
afterEach(() => {
  // Unmounting takes the route from links that are relative to it.
  document.body.innerHTML = ''
})

describe('OffersView', () => {
  it('lists the offers by the name of the space, and searches them', async () => {
    await open('/offers')
    expect(wrapper.text()).toContain('Design')
    expect(wrapper.text()).toContain('gridmandatory')
    await wrapper.find('input[type="search"]').setValue('softly')
    expect(wrapper.text()).toContain('Nothing matches your search')
    await wrapper.find('input[type="search"]').setValue('to tone')
    expect(wrapper.text()).toContain('1 offer matches')
  })

  it('shows the text of a kit before anybody subscribes', async () => {
    permissions = ['read']
    await open('/offers/design/tone')
    expect(wrapper.find('article').text()).toContain('Speak softly.')
    expect(wrapper.text()).toContain('Offered by Design.')
    expect(wrapper.text()).toContain('only when one of your spaces subscribes')
    expect(wrapper.text()).not.toContain('More')
    // Only managers subscribe.
    expect(wrapper.findAll('button').map((b) => b.text())).not.toContain(
      'Subscribe'
    )
  })

  it('subscribes the only managed space to the open kit', async () => {
    await open('/offers/design/tone')
    await press('Subscribe')
    expect(document.querySelector('.v-dialog')?.textContent).not.toContain(
      'Mandatory: '
    )
    await press('Subscribe')
    expect(api.put).toHaveBeenCalledWith(
      '/api/spaces/crew/subscriptions/design',
      { everything: false, kits: { tone: null } }
    )
    expect(wrapper.text()).toContain('gets the kits of Crew')
  })

  it('names the mandatory kits before a space takes everything', async () => {
    await open('/offers')
    await press('Subscribe to a space')
    const [, provider] = selects()
    await provider.vm.$emit('update:modelValue', 'design')
    await flushPromises()
    expect(document.querySelector('.v-dialog')?.textContent).toContain(
      'Mandatory: grid.'
    )
    // The two spaces, and a version for each kit.
    await selects()[3].vm.$emit('update:modelValue', 'v1')
    await press('Subscribe')
    expect(api.put).toHaveBeenCalledWith(
      '/api/spaces/crew/subscriptions/design',
      { everything: true, kits: { tone: 'v1' } }
    )
  })

  it('adds the kit to a subscription without losing the rest of it', async () => {
    const taken = { ...offered('lost'), state: 'not_offered' as const }
    subscriptions = [
      {
        provider: 'design',
        provider_name: 'Design',
        everything: false,
        kits: [
          { ...taken, held: 'v3' },
          { ...offered('grid'), held: 'v1', state: 'available' },
        ],
      },
    ]
    await open('/offers/design/tone')
    await press('Subscribe')
    expect(document.querySelector('.v-dialog')?.textContent).toContain(
      'Not offered any more'
    )
    await press('Save')
    expect(api.put).toHaveBeenCalledWith(
      '/api/spaces/crew/subscriptions/design',
      { everything: false, kits: { lost: 'v3', grid: 'v1', tone: null } }
    )
  })
})
