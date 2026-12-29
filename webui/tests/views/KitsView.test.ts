import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import CatalogList from '@/components/CatalogList.vue'
import { useMe } from '@/composables/useMe'
import KitsView from '@/views/KitsView.vue'

const stub = { template: '<div />' }
const kit = (name: string, space = 'crew', address = name) => ({
  name,
  space,
  address,
})
let kits: object[]
let spaces: object[]
const answers = new Map<string, (names: string[]) => void>()

beforeEach(() => {
  vi.useFakeTimers()
  answers.clear()
  kits = [kit('icons'), kit('music')]
  spaces = []
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/api/kits') return kits
    if (path === '/api/spaces') return spaces
    return new Promise((resolve) =>
      answers.set(path, (names) =>
        resolve({ results: names.map((name) => ({ name, sections: [] })) })
      )
    )
  })
})
afterEach(() => vi.useRealTimers())

async function mountView() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'kits', component: stub },
      { path: '/kit/:space/:name', name: 'kit', component: stub },
      { path: '/spaces', name: 'spaces', component: stub },
      { path: '/spaces/:slug', name: 'space', component: stub },
    ],
  })
  await router.push('/')
  const wrapper = mount(KitsView, {
    global: {
      plugins: [router],
      stubs: { CatalogList: true, KitFinder: true },
    },
  })
  await flushPromises()
  return { wrapper }
}

async function open() {
  const { wrapper } = await mountView()
  const list = wrapper.findComponent(CatalogList)
  const names = () =>
    list.props('entries').map(({ space, name }) => `${space}/${name}`)
  const type = async (text: string) => {
    list.vm.$emit('update:search', text)
    await vi.runAllTimersAsync()
  }
  return { names, type }
}

it('keeps the kits of the latest search when an older answer is late', async () => {
  const { names, type } = await open()
  await type('mu')
  await type('Icon & more')
  answers.get('/api/search?q=Icon%20%26%20more&limit=20')!(['icons'])
  answers.get('/api/search?q=mu&limit=20')!(['music'])
  await flushPromises()
  expect(names()).toEqual(['crew/icons'])
})

it('lists every kit and asks nothing for a single letter', async () => {
  const { names, type } = await open()
  await type('i')
  expect(names()).toEqual(['crew/icons', 'crew/music'])
  expect(answers.size).toBe(0)
})

it('finds the right one of two kits with the same name', async () => {
  kits = [kit('tone', 'crew', 'crew/tone'), kit('tone', 'team', 'team/tone')]
  const { names, type } = await open()
  await type('tone')
  answers.get('/api/search?q=tone&limit=20')!(['team/tone'])
  await flushPromises()
  expect(names()).toEqual(['team/tone'])
})

it.each([
  ['may create a space', true, [], 'Create a space of your own'],
  ['needs an invitation', false, [], 'Ask somebody who manages a space'],
  [
    'manages an empty space',
    false,
    [{ slug: 'crew', name: 'Crew', permissions: ['read', 'manage'] }],
    'Add a source with some to a space that you manage:',
  ],
  [
    'only reads an empty space',
    true,
    [{ slug: 'crew', name: 'Crew', permissions: ['read'] }],
    'Whoever manages a space of yours can add a source',
  ],
])(
  'tells somebody without kits what to do who %s',
  async (_who, may_create_spaces, own, text) => {
    kits = []
    spaces = own
    useMe().me.value = {
      sub: 'ada',
      label: 'Ada',
      admin: false,
      may_create_spaces,
    }
    const { wrapper } = await mountView()
    expect(wrapper.text().replace(/\s+/g, ' ')).toContain(text)
  }
)
