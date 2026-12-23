// Where the user may create a kit: for themselves, in the catalog of a team
// they edit, and, for an admin, company-wide. Catalogs managed in git are not
// offered: nothing can be written there.

import { computed, ref } from 'vue'

import { useTeamCatalog } from './useTeamCatalog'
import { useMe } from './useMe'
import { useTeams } from './useTeams'
import type { KitPlace } from './useKits'

export interface NamedKitPlace extends KitPlace {
  /** Tells the place from the others. */
  key: string
  label: string
}

export function useKitPlaces() {
  const { teams } = useTeams()
  const { isAdmin } = useMe()
  /** Whether a company-wide catalog can be written; unknown until loaded. */
  const companyWritable = ref(false)

  /** Find out whether the company-wide catalog can be written. */
  async function load(): Promise<void> {
    companyWritable.value = false
    if (!isAdmin.value) return
    try {
      const page = await useTeamCatalog(null).getPage()
      companyWritable.value = page.may_edit && page.editable_here
    } catch {
      // Not offered, then.
    }
  }

  const places = computed<NamedKitPlace[]>(() => [
    ...teams.value
      .filter((team) => team.may_edit && team.editable_here)
      .map((team) => ({
        scope: 'team' as const,
        team: team.id,
        key: `team/${team.id}`,
        label: `${team.title} team`,
      })),
    ...(companyWritable.value
      ? [
          {
            scope: 'company-wide' as const,
            key: 'company-wide',
            label: 'Company-wide',
          },
        ]
      : []),
    { scope: 'private' as const, key: 'private', label: 'Only you' },
  ])

  return { places, load }
}
