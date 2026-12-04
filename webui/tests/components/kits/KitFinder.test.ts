import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import KitFinder from '@/components/kits/KitFinder.vue'
import type { KitInfo } from '@/types/kit'

const stub = { template: '<div />' }
const suggestions = {
  confidence: 'medium',
  kits: [
    { name: 'best', description: '', delivery: 'inlined' },
    { name: 'mine', description: '', delivery: 'listed' },
    { name: 'rules', description: '', delivery: 'always' },
  ],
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

beforeEach(() => {
  vi.mocked(api.get).mockImplementation(async (path: string) =>
    path.startsWith('/api/metrics') ? overview : suggestions
  )
})

describe('KitFinder', () => {
  it('shows the use of the kits until a task is entered', async () => {
    const { wrapper, links } = await open('/catalog')
    expect(links()).toEqual(['/kit/b', '/kit/a', '/kit/b', '/kit/c'])

    await wrapper.find('input').setValue('add login')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(api.get).toHaveBeenLastCalledWith(
      '/api/kit-suggestions?task=add%20login'
    )
    expect(links()).toEqual(['/kit/best', '/private-kit/mine', '/kit/rules'])
  })

  it('answers the task in the address', async () => {
    const { wrapper } = await open('/catalog?task=add+login')
    expect(wrapper.findAll('h2').map((h) => h.text())).toEqual([
      'The agent gets this at once',
      'The agent can open these',
      'Offered for every task',
    ])
  })

  it('says when probably no kit fits', async () => {
    vi.mocked(api.get).mockResolvedValue({ ...suggestions, confidence: 'low' })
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
