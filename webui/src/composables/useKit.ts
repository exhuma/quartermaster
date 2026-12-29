// Reading one kit. Errors are thrown to the caller.

import { api } from '@/api'
import type {
  KitDetail,
  KitOutline,
  SectionContent,
  VersionCompare,
} from '@/types/kit'
import type { EntryRef } from './useKits'
import { useLoading } from './useLoading'

const { withLoading } = useLoading()
const enc = encodeURIComponent

/** Return the address of a kit, or of a part of it, in the API. */
export function kitUrl(
  { name, space }: EntryRef,
  part = '',
  query: Record<string, string> = {}
): string {
  return `/api/kits/${enc(name)}${part}?${new URLSearchParams({ space, ...query })}`
}

export function useKit(kit: EntryRef) {
  return {
    getDetail: () => withLoading(api.get<KitDetail>(kitUrl(kit))),
    getOutline: (version: string) =>
      withLoading(
        api.get<KitOutline>(kitUrl(kit, `/versions/${enc(version)}/outline`))
      ),
    getSection: (version: string, id: string) =>
      withLoading(
        api.get<SectionContent>(
          kitUrl(kit, `/versions/${enc(version)}/sections/${enc(id)}`)
        )
      ),
    getChangelog: () =>
      withLoading(api.get<{ changelog: string }>(kitUrl(kit, '/changelog'))),
    compareVersions: (from: string, to: string) =>
      withLoading(
        api.get<VersionCompare>(kitUrl(kit, '/compare', { from, to }))
      ),
  }
}
