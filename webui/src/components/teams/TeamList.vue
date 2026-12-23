<script setup lang="ts">
// The catalogs the user can open: the company-wide one, then their teams.
import { computed, ref } from 'vue'

import type { OwnTeam } from '@/types/team'

/** From this many teams on, a filter is quicker than looking. */
const MANY = 12

const props = defineProps<{
  teams: OwnTeam[]
  /** Whether the first load has finished. */
  loaded: boolean
  /** Whether to offer the company-wide catalog. */
  companyWide: boolean
}>()

const filter = ref<string | null>('')
const shown = computed(() => {
  const term = (filter.value ?? '').trim().toLowerCase()
  return props.teams.filter((team) =>
    `${team.title} ${team.id}`.toLowerCase().includes(term)
  )
})
</script>

<template>
  <v-list
    v-if="companyWide"
    class="pb-0"
    aria-labelledby="everyone-heading"
    role="group"
  >
    <v-list-subheader id="everyone-heading">Everyone</v-list-subheader>
    <v-list-item
      :to="{ name: 'company-catalog' }"
      title="Company-wide"
      color="primary"
    />
  </v-list>

  <v-list aria-labelledby="teams-heading" role="group">
    <v-list-subheader id="teams-heading">Your teams</v-list-subheader>
    <div v-if="teams.length >= MANY" class="px-3 pb-2">
      <v-text-field
        v-model="filter"
        label="Filter teams"
        type="search"
        single-line
        clearable
      />
    </div>
    <v-list-item
      v-for="team in shown"
      :key="team.id"
      :to="{ name: 'team', params: { id: team.id } }"
      :title="team.title"
      color="primary"
    >
      <template v-if="team.git" #append>
        <span class="ml-3 text-medium-emphasis">managed in git</span>
      </template>
    </v-list-item>
  </v-list>

  <p v-if="loaded && !shown.length" class="px-4 text-medium-emphasis">
    {{ teams.length ? 'No team matches.' : 'You are not in a team.' }}
  </p>
</template>
