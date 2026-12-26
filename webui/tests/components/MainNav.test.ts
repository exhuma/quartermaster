import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

import MainNav from '@/components/MainNav.vue'

const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/:page', component: { template: '<div />' } }],
})

describe('MainNav', () => {
  it('marks the open page and offers pages that do not fit under "More"', async () => {
    // jsdom has no layout: the bar is 150 wide, everything in it 50.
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
    vi.spyOn(Element.prototype, 'clientWidth', 'get').mockReturnValue(150)
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue(
      new DOMRect(0, 0, 50, 44)
    )
    const wrapper = mount(MainNav, {
      props: {
        entries: ['Kits', 'Prompts', 'Metrics', 'Connect'].map((title) => ({
          title,
          to: `/${title}`,
          pages: [title, `${title}-detail`],
        })),
        page: 'Connect-detail',
      },
      global: { plugins: [router] },
      attachTo: document.body,
    })
    measure()
    await flushPromises()

    const open = wrapper.findAll('nav > .part .current')
    expect(open.map((link) => link.text())).toEqual(['Connect'])
    await wrapper.find('nav > .part button').trigger('click')
    await flushPromises()
    const items = [...document.querySelectorAll('.v-list-item')]
    expect(items.map((item) => item.getAttribute('href'))).toEqual([
      '/Prompts',
      '/Metrics',
    ])
    wrapper.unmount()
  })
})
