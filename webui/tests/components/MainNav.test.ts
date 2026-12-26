import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

import MainNav from '@/components/MainNav.vue'

const titles = ['Kits', 'Teams', 'Prompts', 'Metrics', 'Connect']
const entries = titles.map((title) => ({
  title,
  to: `/${title}`,
  pages: [title],
}))
const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/:page', component: { template: '<div />' } }],
})

// jsdom has no layout: the bar gets `room`, everything in it is 50 wide.
async function mountNav(room: number, page: string) {
  let measure = () => {}
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(callback: () => void) {
        measure = callback
      }
      observe() {}
      unobserve() {}
      disconnect() {}
    }
  )
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(
    function (this: Element) {
      return new DOMRect(0, 0, this.matches('nav') ? room : 50, 44)
    }
  )
  const wrapper = mount(MainNav, {
    props: { entries, page },
    global: { plugins: [router] },
    attachTo: document.body,
  })
  measure()
  await flushPromises()
  return wrapper
}

afterEach(() => {
  vi.restoreAllMocks()
  document.body.innerHTML = ''
})

describe('MainNav', () => {
  it.each([
    ['all pages when they just fit', 250, 'Kits', titles],
    ['the first pages', 249, 'Kits', ['Kits', 'Teams', 'Prompts', 'More']],
    [
      'the open page last',
      200,
      'Connect',
      ['Kits', 'Teams', 'Connect', 'More'],
    ],
    ['only the open page on a tiny bar', 60, 'Metrics', ['Metrics', 'More']],
    ['no page when none is open on a tiny bar', 60, 'Help', ['More']],
  ])('shows %s', async (_, room, page, expected) => {
    const wrapper = await mountNav(room, page)
    const bar = wrapper.findAll('nav > a, nav > button').map((e) => e.text())
    expect(bar).toEqual(expected)
    expect(wrapper.findAll('nav > a.current').map((e) => e.text())).toEqual(
      titles.filter((title) => title === page)
    )
    wrapper.unmount()
  })

  it('offers the pages that do not fit under "More"', async () => {
    const wrapper = await mountNav(200, 'Connect')
    await wrapper.find('nav > button').trigger('click')
    await flushPromises()
    const items = [...document.querySelectorAll('.v-list-item')]
    expect(items.map((item) => item.getAttribute('href'))).toEqual([
      '/Prompts',
      '/Metrics',
    ])
    wrapper.unmount()
  })
})
