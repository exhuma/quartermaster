import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import KitList, { type KitEntry } from '@/components/kits/KitList.vue'
import { useTeams } from '@/composables/useTeams'
import type { KitInfo } from '@/types/kit'

const stub = { template: '<div />' }

function kit(name: string, kind: string, team: string | null): KitInfo {
  return {
    name,
    private: false,
    description: '',
    mandatory: name === 'brand-0',
    source: { kind, team, title: team && 'Design' },
  } as KitInfo
}

const design = Array.from({ length: 12 }, (_, i) =>
  kit(`brand-${i}`, 'team', 'design')
)
const company = [kit('tone', 'company-wide', null)]
const all: KitEntry[] = [...design, ...company].map((k) => ({ kit: k }))

async function show(props: Record<string, unknown> = {}) {
  useTeams().teams.value = [
    {
      id: 'design',
      title: 'Design',
      may_edit: true,
      editable_here: true,
      git: null,
    },
  ]
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/kit/:name', name: 'kit', component: stub }],
  })
  const wrapper = mount(KitList, {
    props: {
      entries: all,
      searching: false,
      loaded: true,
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

describe('KitList', () => {
  it('opens the team and folds the company-wide kits, with counts', async () => {
    const { wrapper, rows, head } = await show()
    expect(head('Design').attributes('aria-expanded')).toBe('true')
    expect(head('Design').text()).toContain('12')
    expect(head('Company-wide').attributes('aria-expanded')).toBe('false')
    expect(rows()).not.toContain('tone')
    expect(wrapper.text()).toContain('mandatory')

    await head('Company-wide').trigger('click')
    expect(rows()).toContain('tone')
  })

  it('shows a first part of a long group and the rest on request', async () => {
    const { wrapper, rows } = await show()
    expect(rows().filter((r) => r.startsWith('brand'))).toHaveLength(7)
    await wrapper.find('.more').trigger('click')
    expect(rows().filter((r) => r.startsWith('brand'))).toHaveLength(12)
    expect(wrapper.find('.more').exists()).toBe(false)
  })

  it('opens the group of the open kit and shows the kit', async () => {
    const { rows, head } = await show({
      current: { name: 'tone', private: false },
    })
    expect(head('Company-wide').attributes('aria-expanded')).toBe('true')
    expect(rows()).toContain('tone')
  })

  it('opens every group with a hit while searching, and counts the hits', async () => {
    const hits: KitEntry[] = [{ kit: design[9] }, { kit: company[0] }]
    const { head, rows } = await show({ entries: hits, searching: true })
    expect(head('Design').attributes('aria-expanded')).toBe('true')
    expect(head('Company-wide').attributes('aria-expanded')).toBe('true')
    expect(head('Design').text()).toContain('1')
    expect(rows()).toEqual(['brand-9', 'tone'])
  })
})
