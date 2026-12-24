// What a kit page says about the kit's origin and who may change it.

import { computed, ref, watch, type Ref } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { provenanceText } from '@/format'
import type { KitDetail, KitSource } from '@/types/kit'
import { useTeamCatalog } from './useTeamCatalog'
import { useTeams } from './useTeams'

function ofAnotherTeam(source: KitSource | undefined): boolean {
  return source?.kind === 'subscribed' || source?.kind === 'offered'
}

export function useKitAccess(
  detail: Ref<KitDetail | null>,
  isPrivate: boolean
) {
  const { teams } = useTeams()
  const companySource = ref<string | null>(null)

  const source = computed(() => detail.value?.source)
  const canEdit = computed(
    () => !!detail.value?.editable && detail.value.editable_here
  )
  const managedInGit = computed(
    () =>
      !isPrivate &&
      !!detail.value &&
      !detail.value.editable_here &&
      !ofAnotherTeam(source.value)
  )

  // Only the page of the company-wide catalog knows where it comes from.
  watch(
    [managedInGit, source],
    async () => {
      if (!managedInGit.value || source.value?.kind !== 'company-wide') return
      try {
        const page = await useTeamCatalog(null).getPage()
        companySource.value = page.git?.source_url ?? null
      } catch {
        companySource.value = null
      }
    },
    { immediate: true }
  )

  /** Where the kit's git repository is, when it is managed there. */
  const git = computed(() => {
    if (!managedInGit.value || !source.value) return null
    const { kind, team } = source.value
    const url =
      kind === 'company-wide'
        ? companySource.value
        : (teams.value.find((t) => t.id === team)?.git?.source_url ?? null)
    return { url }
  })

  /** The page where the user can change what holds for the kit. */
  const link = computed<{ to: RouteLocationRaw; text: string } | null>(() => {
    if (isPrivate || !canEdit.value || !source.value) return null
    const { kind, team, title } = source.value
    if (kind === 'team') {
      return {
        to: { name: 'team', params: { id: team } },
        text: `Change in ${title ?? team}`,
      }
    }
    return kind === 'company-wide'
      ? {
          to: { name: 'company-catalog' },
          text: 'Change in the company-wide catalog',
        }
      : null
  })

  const text = computed(() =>
    detail.value ? provenanceText(detail.value, isPrivate) : ''
  )

  /** Why the user cannot change the kit; empty when they can. */
  const readOnlyReason = computed(() => {
    if (isPrivate || !detail.value || !source.value) return ''
    if (canEdit.value) return ''
    const { kind, title, team } = source.value
    if (ofAnotherTeam(source.value))
      return `Only ${title ?? team} can change this kit.`
    if (!detail.value.editable_here) {
      return 'This kit is managed in git, so it cannot be changed here.'
    }
    return kind === 'company-wide'
      ? 'Only admins can change company-wide kits.'
      : `Only editors of ${title ?? team} can change this kit.`
  })

  return { text, link, git, readOnlyReason }
}
