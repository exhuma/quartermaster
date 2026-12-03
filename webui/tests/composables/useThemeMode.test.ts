import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'

import { storedThemeMode, useThemeMode } from '@/composables/useThemeMode'

function open() {
  return mount(
    defineComponent({ setup: () => useThemeMode(), render: () => h('div') })
  )
}

beforeEach(() => localStorage.clear())

describe('useThemeMode', () => {
  it('follows the operating system until the user chooses', () => {
    expect(storedThemeMode()).toBe('system')
    expect(open().vm.mode).toBe('system')
  })

  it('applies and remembers a choice', () => {
    const { vm } = open()
    vm.setMode('light')
    expect(vm.mode).toBe('light')
    expect(storedThemeMode()).toBe('light')
    vm.setMode('system')
    expect(vm.mode).toBe('system')
  })
})
