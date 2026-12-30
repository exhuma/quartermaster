// The kits the user's agents get.

import { ref } from 'vue'

import { api, errorMessage } from '@/api'
import type {
  EntryName,
  KitInfo,
  KitSearchResponse,
  KitSearchResult,
} from '@/types/kit'
import { useLoading } from './useLoading'

const kits = ref<KitInfo[]>([])
const loaded = ref(false)
const error = ref('')

const { withLoading } = useLoading()

/** Search the kits and their content; the best match comes first. */
export async function findKits(query: string): Promise<KitSearchResult[]> {
  const response = await withLoading(
    api.get<KitSearchResponse>(
      `/api/search?q=${encodeURIComponent(query)}&limit=20`
    )
  )
  return response.results
}

/** Names a kit or a prompt without doubt. */
export type EntryRef = Pick<EntryName, 'name' | 'space'>

/** Return the page of a kit, opened at one of its sections if given. */
export function kitRoute({ name, space }: EntryRef, section?: string) {
  return {
    name: 'kit',
    params: { space, name },
    query: section ? { section } : {},
  }
}

export function useKits() {
  async function fetchKits(): Promise<void> {
    error.value = ''
    try {
      kits.value = await withLoading(api.get<KitInfo[]>('/api/kits'))
    } catch (err) {
      error.value = errorMessage(err)
    } finally {
      loaded.value = true
    }
  }

  return { kits, loaded, error, fetchKits }
}
