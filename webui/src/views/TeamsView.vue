<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'

import SplitView from '@/components/SplitView.vue'
import TeamList from '@/components/teams/TeamList.vue'
import TeamPane from '@/components/teams/TeamPane.vue'
import { useKits } from '@/composables/useKits'
import { useMe } from '@/composables/useMe'
import { useTeams } from '@/composables/useTeams'

const route = useRoute()
const { isAdmin } = useMe()
const { teams, loaded, error, fetchTeams } = useTeams()
const { loaded: kitsLoaded, fetchKits } = useKits()

const isCompany = computed(() => route.name === 'company-catalog')
const id = computed(() =>
  isCompany.value ? null : String(route.params.id ?? '')
)

onMounted(() => {
  void fetchTeams()
  // The links to kits need them.
  if (!kitsLoaded.value) void fetchKits()
})
</script>

<template>
  <SplitView :open="isCompany || !!id" :back="{ name: 'teams' }">
    <template #list>
      <TeamList :teams="teams" :loaded="loaded" :company-wide="isAdmin" />
    </template>

    <v-alert v-if="error" type="error" class="mb-4" :text="error" />
    <TeamPane v-if="isCompany || id" :key="id ?? ''" :id="id" />
    <p v-else-if="teams.length || isAdmin" class="text-medium-emphasis">
      Select {{ teams.length ? 'a team' : 'Company-wide' }} to see what agents
      get.
    </p>
  </SplitView>
</template>
