// The prompts the user can see: the shared ones and their own private ones.

import { ref } from 'vue'

import { api, errorMessage } from '@/api'
import type { PromptDetail, PromptInfo } from '@/types/prompt'
import { useLoading } from './useLoading'

const prompts = ref<PromptInfo[]>([])
const loaded = ref(false)
const error = ref<string | null>(null)

const { withLoading } = useLoading()

function path(isPrivate: boolean, name = ''): string {
  const base = isPrivate ? '/api/private-prompts' : '/api/prompts'
  return name ? `${base}/${encodeURIComponent(name)}` : base
}

export function usePrompts() {
  async function fetchPrompts(): Promise<void> {
    error.value = null
    try {
      const [own, shared] = await withLoading(
        Promise.all(
          [true, false].map((isPrivate) =>
            api.get<PromptInfo[]>(path(isPrivate))
          )
        )
      )
      prompts.value = [
        ...own.map((prompt) => ({ ...prompt, private: true })),
        ...shared.map((prompt) => ({ ...prompt, private: false })),
      ]
    } catch (err) {
      error.value = errorMessage(err)
    } finally {
      loaded.value = true
    }
  }

  function fetchPrompt(
    name: string,
    isPrivate: boolean
  ): Promise<PromptDetail> {
    return withLoading(api.get<PromptDetail>(path(isPrivate, name)))
  }

  return {
    prompts,
    loaded,
    error,
    fetchPrompts,
    fetchPrompt,
  }
}
