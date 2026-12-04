import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'

const isEditor = ref(true)
vi.mock('@/composables/useMe', () => ({ useMe: () => ({ isEditor }) }))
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
let editable = true

async function open(query = '') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/kit/:name',
        component: KitPane,
        props: { name: 'demo', version: '', isPrivate: false },
      },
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
  isEditor.value = true
  editable = true
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.endsWith('/outline')) return { summary: 'Demo', sections }
    const id = path.split('/sections/')[1]
    if (id) return { id, title: id, gloss: '', body: `# Text of ${id}` }
    return {
      name: 'demo',
      versions: ['v1'],
      latest_version: 'v1',
      source_layer: 'base',
      editable,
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

  it.each([
    ['the user is no editor', () => (isEditor.value = false)],
    ['its layer is read-only', () => (editable = false)],
  ])('offers no changes when %s', async (_reason, arrange) => {
    arrange()
    const { wrapper, button } = await open()
    expect(wrapper.text()).toContain('read-only')
    expect(button('Edit section')).toBeUndefined()
    expect(button('Add section')).toBeUndefined()
  })
})
