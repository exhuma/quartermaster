// Reading one kit, shared or private. Errors are thrown to the caller.

import { api } from '@/api'
import type {
  Applicability,
  KitDetail,
  KitOutline,
  SectionContent,
  VersionCompare,
} from '@/types/kit'
import { kitPath } from './useKits'
import { useLoading } from './useLoading'

const { withLoading } = useLoading()
const enc = encodeURIComponent

export function useKit(name: string, isPrivate = false) {
  const kit = kitPath(name, isPrivate)
  const section = (version: string, id: string) =>
    `${kit}/versions/${enc(version)}/sections/${enc(id)}`

  return {
    getDetail: () => withLoading(api.get<KitDetail>(kit)),
    getOutline: (version: string) =>
      withLoading(
        api.get<KitOutline>(`${kit}/versions/${enc(version)}/outline`)
      ),
    getSection: (version: string, id: string) =>
      withLoading(api.get<SectionContent>(section(version, id))),

    // Shared kits only.
    getApplicability: () =>
      withLoading(api.get<Applicability>(`${kit}/applicability`)),
    getChangelog: () =>
      withLoading(api.get<{ changelog: string }>(`${kit}/changelog`)),
    compareVersions: (from: string, to: string) =>
      withLoading(
        api.get<VersionCompare>(
          `${kit}/compare?from=${enc(from)}&to=${enc(to)}`
        )
      ),
  }
}
