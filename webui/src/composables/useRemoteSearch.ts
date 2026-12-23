// A search field answered by the server: waits for a pause in the typing and
// ignores answers to an earlier text.

import { onScopeDispose, ref, watch, type Ref } from 'vue'

import { errorMessage } from '@/api'

const PAUSE_MS = 250

/**
 * Search with *find* at once, and again whenever `query` changes. A query
 * shorter than *minLength* finds nothing without asking.
 */
export function useRemoteSearch<T>(
  find: (query: string) => Promise<T[]>,
  minLength = 0
) {
  /** Null when the field was cleared. */
  const query = ref<string | null>('')
  const results = ref([]) as Ref<T[]>
  const pending = ref(false)
  const error = ref('')

  let latest = 0
  let timer: ReturnType<typeof setTimeout> | undefined

  const text = () => (query.value ?? '').trim()

  async function run(call: number): Promise<void> {
    try {
      const found = await find(text())
      if (call !== latest) return
      results.value = found
    } catch (err) {
      if (call !== latest) return
      results.value = []
      error.value = errorMessage(err)
    }
    pending.value = false
  }

  function start(pause: number): void {
    const call = ++latest
    error.value = ''
    clearTimeout(timer)
    pending.value = text().length >= minLength
    if (!pending.value) {
      results.value = []
      return
    }
    timer = setTimeout(() => void run(call), pause)
  }

  watch(query, () => start(PAUSE_MS))
  start(0)
  onScopeDispose(() => {
    latest++
    clearTimeout(timer)
  })

  return { query, results, pending, error }
}
