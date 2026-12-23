<script setup lang="ts">
// Why a kit is mandatory and where it comes from, or why agents miss it.
import { computed } from 'vue'

import { sourceText } from '@/format'
import type { MandatoryKit, UnseenEntry } from '@/types/team'

const props = defineProps<{
  /** The kit, if agents can get it. */
  kit?: MandatoryKit
  /** The entry, if they cannot. */
  unseen?: UnseenEntry
  /** The team whose page it is on; null for the company-wide catalog. */
  team: string | null
}>()

const trouble = computed(() => {
  if (props.kit?.broken) return 'cannot be loaded'
  if (!props.unseen) return ''
  const { team, team_title: title } = props.unseen
  return title && team !== props.team
    ? `no longer offered by ${title}`
    : 'no longer available'
})

const state = computed(() => {
  const scopes = props.kit?.mandatory_by.map((list) => list.scope) ?? []
  if (!scopes.includes('company-wide')) return 'mandatory'
  return scopes.includes('team')
    ? 'mandatory here and for everyone'
    : 'mandatory for everyone'
})
</script>

<template>
  <template v-if="trouble">
    {{ state }} · <strong>{{ trouble }}</strong
    >, so agents do not get it
  </template>
  <template v-else-if="kit">
    {{ state }}<template v-if="team"> · {{ sourceText(kit.source) }}</template>
  </template>
</template>
