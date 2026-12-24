import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, nextTick, type EffectScope } from 'vue'

import { useRemoteSearch } from '@/composables/useRemoteSearch'

let scope: EffectScope
beforeEach(() => {
  vi.useFakeTimers()
  scope = effectScope()
})
afterEach(() => {
  scope.stop()
  vi.useRealTimers()
})

it('asks once for a text typed quickly and ignores earlier answers', async () => {
  const answers: Record<string, (found: string[]) => void> = {}
  const find = vi.fn(
    (query: string) =>
      new Promise<string[]>((resolve) => (answers[query] = resolve))
  )
  const search = scope.run(() => useRemoteSearch(find))!
  await vi.runAllTimersAsync()

  for (const text of ['i', 'ic', 'icon']) {
    search.query.value = text
    await vi.advanceTimersByTimeAsync(100)
  }
  await vi.runAllTimersAsync()
  expect(find.mock.calls).toEqual([[''], ['icon']])

  answers['icon'](['icon-library'])
  await nextTick()
  answers['']?.(['everything'])
  await nextTick()
  expect(search.results.value).toEqual(['icon-library'])
  expect(search.pending.value).toBe(false)
})
