import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import KitList from '@/components/kits/KitList.vue'
import KitsView from '@/views/KitsView.vue'

const stub = { template: '<div />' }
const answers = new Map<string, (names: string[]) => void>()

beforeEach(() => {
  vi.useFakeTimers()
  answers.clear()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path === '/api/kits') return [{ name: 'icons' }, { name: 'music' }]
    if (path === '/api/private-kits') return []
    return new Promise((resolve) =>
      answers.set(path, (names) =>
        resolve({ results: names.map((name) => ({ name, sections: [] })) })
      )
    )
  })
})
afterEach(() => vi.useRealTimers())

async function open() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'kits', component: stub },
      { path: '/kit/:name', name: 'kit', component: stub },
    ],
  })
  await router.push('/')
  const wrapper = mount(KitsView, {
    global: {
      plugins: [router],
      stubs: { KitList: true, KitFinder: true, NewKitDialog: true },
    },
  })
  await flushPromises()
  const list = wrapper.findComponent(KitList)
  const names = () => list.props('entries').map(({ kit }) => kit.name)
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
  expect(names()).toEqual(['icons'])
})

it('lists every kit and asks nothing for a single letter', async () => {
  const { names, type } = await open()
  await type('i')
  expect(names()).toEqual(['icons', 'music'])
  expect(answers.size).toBe(0)
})
