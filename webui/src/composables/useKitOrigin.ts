// What a kit page says about where the kit comes from, and where its owner
// changes who gets it.

import { computed, ref, watch, type Ref } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { provenanceText } from '@/format'
import type { KitDetail } from '@/types/kit'
import type { TeamSummary } from '@/types/team'
import { useTeamCatalog } from './useTeamCatalog'
import { useTeams } from './useTeams'

export function useKitOrigin(
  detail: Ref<KitDetail | null>,
  isPrivate: boolean
) {
  const { teams } = useTeams()
  const company = ref<TeamSummary | null>(null)

  const source = computed(() => detail.value?.source)

  watch(
    () => source.value?.kind,
    async (kind) => {
      if (kind !== 'company-wide') return
      try {
        company.value = await useTeamCatalog(null).getPage()
      } catch {
        company.value = null
      }
    },
    { immediate: true }
  )

  /** The catalog that holds the kit, unless another team owns it. */
  const catalog = computed<TeamSummary | null>(() => {
    if (source.value?.kind === 'company-wide') return company.value
    if (source.value?.kind !== 'team') return null
    return teams.value.find((t) => t.id === source.value?.team) ?? null
  })

  /** Where the kit's git repository is, when it is managed there. */
  const git = computed(() => {
    const managed = catalog.value?.git
    return managed ? { url: managed.source_url } : null
  })

  /** The page where the user can change what holds for the kit. */
  const link = computed<{ to: RouteLocationRaw; text: string } | null>(() => {
    if (!catalog.value?.may_edit || !catalog.value.editable_here) return null
    const { id, title } = catalog.value
    return id === null
      ? {
          to: { name: 'company-catalog' },
          text: 'Change in the company-wide catalog',
        }
      : { to: { name: 'team', params: { id } }, text: `Change in ${title}` }
  })

  const text = computed(() =>
    detail.value ? provenanceText(detail.value, isPrivate) : ''
  )

  return { text, link, git }
}
