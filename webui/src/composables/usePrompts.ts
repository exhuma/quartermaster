// The prompts the user's agents get.

import { ref } from 'vue'

import { api, errorMessage } from '@/api'
import type { PromptDetail, PromptInfo } from '@/types/prompt'
import type { EntryRef } from './useKits'
import { useLoading } from './useLoading'

const prompts = ref<PromptInfo[]>([])
const loaded = ref(false)
const error = ref('')

const { withLoading } = useLoading()

/** Return the page of a prompt. */
export function promptRoute({ name, space }: EntryRef) {
  return { name: 'prompt', params: { space, name } }
}

export function usePrompts() {
  async function fetchPrompts(): Promise<void> {
    error.value = ''
    try {
      prompts.value = await withLoading(api.get<PromptInfo[]>('/api/prompts'))
    } catch (err) {
      error.value = errorMessage(err)
    } finally {
      loaded.value = true
    }
  }

  function fetchPrompt({ name, space }: EntryRef): Promise<PromptDetail> {
    const query = new URLSearchParams({ space })
    return withLoading(
      api.get<PromptDetail>(`/api/prompts/${encodeURIComponent(name)}?${query}`)
    )
  }

  return { prompts, loaded, error, fetchPrompts, fetchPrompt }
}
