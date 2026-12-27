// The kits the user can see: the shared catalog and their own private kits.

import { ref } from 'vue'

import { api, errorMessage } from '@/api'
import type {
  KitInfo,
  KitSearchResponse,
  KitSearchResult,
  KitSource,
} from '@/types/kit'
import { useLoading } from './useLoading'

const kits = ref<KitInfo[]>([])
const loaded = ref(false)
const error = ref<string | null>(null)

const { withLoading } = useLoading()

/** Search the shared kits and their content; the best match comes first. */
export async function findKits(query: string): Promise<KitSearchResult[]> {
  const response = await withLoading(
    api.get<KitSearchResponse>(
      `/api/search?q=${encodeURIComponent(query)}&limit=20`
    )
  )
  return response.results
}

/** Return the API path of the shared or the private kits. */
export function kitsPath(isPrivate: boolean): string {
  return isPrivate ? '/api/private-kits' : '/api/kits'
}

/**
 * Return the API path of one kit. The name of a shared kit may be the address
 * `team/name` of a team's kit, which is read from that team's layer.
 */
export function kitPath(name: string, isPrivate = false): string {
  const parts = name.split('/').map(encodeURIComponent)
  const root = kitsPath(isPrivate)
  return parts.length > 1
    ? `${root}/layers/${parts.join('/')}`
    : `${root}/${parts[0]}`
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

/**
 * Return the address under which the user sees a team's kit. The name a team
 * uses may mean another kit to a user who is in several teams, so the kit is
 * looked up by where it comes from.
 */
function addressOf(name: string, team: string | null): string {
  const nameOf = (text: string) => text.slice(text.indexOf('/') + 1)
  const bare = nameOf(name)
  const listed = kits.value.find(
    (kit) =>
      !kit.private && nameOf(kit.name) === bare && kit.source.team === team
  )
  return listed?.name ?? (team ? `${team}/${bare}` : bare)
}

/** Return the page of a kit a team's list names. */
export function teamKitRoute(
  address: string,
  source: Pick<KitSource, 'team'>
): ReturnType<typeof kitRoute> {
  return kitRoute({ name: addressOf(address, source.team), private: false })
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

  return { kits, loaded, error, fetchKits }
}
