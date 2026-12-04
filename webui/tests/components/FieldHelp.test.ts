import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import FieldHelp from '@/components/FieldHelp.vue'

function mountFieldHelp(text: string) {
  return mount(FieldHelp, {
    props: { text },
    attachTo: document.body,
  })
}

describe('FieldHelp', () => {
  it('renders an info icon that activates a tooltip carrying the text', () => {
    const text = 'What this field is for.'
    const wrapper = mountFieldHelp(text)
    // The hoverable activator: an icon (not buried in a pointer-events:none
    // field label) exposing the text for assistive tech.
    const icon = wrapper.find('[role="img"]')
    expect(icon.exists()).toBe(true)
    expect(icon.attributes('aria-label')).toBe(text)
    // The tooltip is wired with the same description as its content.
    expect(document.body.textContent).toContain(text)
    wrapper.unmount()
  })
})
