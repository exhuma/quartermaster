import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import CatalogList, { type CatalogEntry } from '@/components/CatalogList.vue'
import { useSpaces } from '@/composables/useSpaces'
import type { Space } from '@/types/space'

const stub = { template: '<div />' }

function entry(name: string, space: string): CatalogEntry {
  return {
    name,
    space,
    description: '',
    mandatory: name === 'brand-0',
    error: name === 'torn' ? 'no index' : null,
    to: `/kit/${space}/${name}`,
  }
}

const crew = Array.from({ length: 12 }, (_, i) => entry(`brand-${i}`, 'crew'))
const guides = [entry('tone', 'guides'), entry('torn', 'guides')]

async function show(props: Record<string, unknown> = {}) {
  useSpaces().spaces.value = [{ slug: 'crew', name: 'The crew' } as Space]
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/kit/:space/:name', component: stub }],
  })
  const wrapper = mount(CatalogList, {
    props: {
      entries: [...crew, ...guides],
      noun: 'kits',
      searching: false,
      current: null,
      search: '',
      ...props,
    },
    global: { plugins: [router] },
  })
  await flushPromises()
  const rows = () => wrapper.findAll('a').map((a) => a.text())
  const head = (title: string) =>
    wrapper.findAll('h2 button').find((b) => b.text().startsWith(title))!
  return { wrapper, rows, head }
}

describe('CatalogList', () => {
  it('shows a first part of a long group and the rest on request', async () => {
    const { wrapper, rows } = await show()
    expect(rows().filter((r) => r.startsWith('brand'))).toHaveLength(7)
    await wrapper.find('.more').trigger('click')
    expect(rows().filter((r) => r.startsWith('brand'))).toHaveLength(12)
    expect(wrapper.find('.more').exists()).toBe(false)
  })

  it('groups by space, marks what is mandatory and what is broken, and folds', async () => {
    const { wrapper, rows, head } = await show()
    expect(head('The crew').text()).toContain('12')
    expect(wrapper.text()).toContain('mandatory')
    expect(wrapper.text()).toContain('Cannot be loaded: no index')
    expect(rows()).not.toContain('torn')

    await head('guides').trigger('click')
    expect(head('guides').attributes('aria-expanded')).toBe('false')
    expect(rows()).not.toContain('tone')
  })

  it('opens the group of the open entry, not of its namesake', async () => {
    const twin = entry('tone', 'crew')
    const { rows, head } = await show({
      entries: [twin, ...guides],
      current: { name: 'tone', space: 'guides' },
    })
    // The test before has folded it.
    expect(head('guides').attributes('aria-expanded')).toBe('true')
    expect(rows()).toEqual(['tone', 'tone'])
  })

  it('opens every group with a hit while searching, and counts the hits', async () => {
    const { head, rows } = await show({
      entries: [crew[9], guides[0]],
      searching: true,
    })
    expect(head('The crew').attributes('aria-expanded')).toBe('true')
    expect(head('The crew').text()).toContain('1')
    expect(rows()).toEqual(['tone', 'brand-9'])
  })
})
