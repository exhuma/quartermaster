// Which kits an agent would get for a task and a context (the work's field).
// The context may be private, so it is sent in the body and kept only in
// memory: it is never in an address.

import { ref } from 'vue'

import { api } from '@/api'
import type { KitSuggestions } from '@/types/kit'
import { useLoading } from './useLoading'

const { withLoading } = useLoading()

/** The context the user last typed, kept while the page is left and entered. */
const context = ref('')

export function useKitFinder() {
  function suggest(task: string, about: string): Promise<KitSuggestions> {
    const text = about.trim()
    return withLoading(
      api.post<KitSuggestions>('/api/kit-suggestions', {
        task,
        ...(text ? { context: text } : {}),
      })
    )
  }

  return { context, suggest }
}
