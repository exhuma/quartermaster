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
export function addressOf(name: string, team: string | null): string {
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

/** Where a new kit goes. */
export interface KitPlace {
  scope: 'private' | 'team' | 'company-wide'
  /** The team, for a team's catalog. */
  team?: string
}

function createPath({ scope, team }: KitPlace): string {
  if (scope === 'private') return kitsPath(true)
  return scope === 'team'
    ? `/api/kits/layers/${encodeURIComponent(team ?? '')}`
    : kitsPath(false)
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
    place: KitPlace
  ): Promise<void> {
    await withLoading(
      api.post(createPath(place), {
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
    await withLoading(api.delete(kitPath(name, isPrivate)))
    await fetchKits()
  }

  return { kits, loaded, error, fetchKits, createKit, deleteKit }
}
