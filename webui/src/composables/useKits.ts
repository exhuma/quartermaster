// The kits the user can see: the shared catalog and their own private kits.

import { ref } from 'vue'

import { api, errorMessage } from '@/api'
import type { KitInfo } from '@/types/kit'
import { useLoading } from './useLoading'

const kits = ref<KitInfo[]>([])
const loaded = ref(false)
const error = ref<string | null>(null)

const { withLoading } = useLoading()

/** Return the API path of the shared or the private kits. */
export function kitsPath(isPrivate: boolean): string {
  return isPrivate ? '/api/private-kits' : '/api/kits'
}

/** Return the page of a kit, opened at one of its sections if given. */
export function kitRoute(
  kit: Pick<KitInfo, 'name' | 'private'>,
  section?: string
) {
  return {
    name: kit.private ? 'private-kit' : 'kit',
    params: { name: kit.name },
    query: section ? { section } : {},
  }
}

export function useKits() {
  async function fetchKits(): Promise<void> {
    error.value = null
    try {
      const [own, shared] = await withLoading(
        Promise.all(
          [true, false].map((isPrivate) =>
            api.get<KitInfo[]>(kitsPath(isPrivate))
          )
        )
      )
      kits.value = [
        ...own.map((kit) => ({ ...kit, private: true })),
        ...shared.map((kit) => ({ ...kit, private: false })),
      ]
    } catch (err) {
      error.value = errorMessage(err)
    } finally {
      loaded.value = true
    }
  }

  /** Create a kit with one starter section. */
  async function createKit(
    name: string,
    summary: string,
    isPrivate: boolean
  ): Promise<void> {
    await withLoading(
      api.post(kitsPath(isPrivate), {
        name,
        summary,
        sections: [
          {
            file: 'invariant.md',
            title: 'Invariants',
            gloss: 'Core invariants for this kit.',
            always_load: true,
            body: `# ${name}\n\nDescribe the invariants here.\n`,
          },
        ],
      })
    )
    await fetchKits()
  }

  async function deleteKit(name: string, isPrivate: boolean): Promise<void> {
    await withLoading(
      api.delete(`${kitsPath(isPrivate)}/${encodeURIComponent(name)}`)
    )
    await fetchKits()
  }

  return { kits, loaded, error, fetchKits, createKit, deleteKit }
}
