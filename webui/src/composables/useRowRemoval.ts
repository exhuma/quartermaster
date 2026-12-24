// Taking a row off a list on a team's page: ask first, then change it on the
// server, and show why when that fails.

import { nextTick, ref } from 'vue'

import { errorMessage } from '@/api'

/** Focus an element of the page by its id, once it is there. */
export async function focusOn(id: string): Promise<void> {
  await nextTick()
  document.getElementById(id)?.focus()
}

/**
 * @param heading The id of the list's title, which gets the focus when the
 *   row is gone.
 */
export function useRowRemoval<Row>(heading: string) {
  /** The row the user is asked about. */
  const asking = ref<Row | null>(null)
  /** The key of the row that could not be removed, and why. */
  const failed = ref({ key: '', text: '' })

  async function remove(key: string, work: () => Promise<void>): Promise<void> {
    failed.value = { key: '', text: '' }
    try {
      await work()
      await focusOn(heading)
    } catch (err) {
      failed.value = { key, text: errorMessage(err) }
    }
  }

  return { asking, failed, remove }
}
