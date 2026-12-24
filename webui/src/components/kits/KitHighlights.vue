<script setup lang="ts">
// A short look at how the kits were used in the last 7 days, and at what other
// teams offer. A part without anything to show is left out: the Metrics page
// explains why there are no figures.
import { computed, onMounted, ref } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { teamKitRoute } from '@/composables/useKits'
import { getOverview } from '@/composables/useMetrics'
import { getOffers } from '@/composables/useOffers'
import { useTeams } from '@/composables/useTeams'
import { subscribersText } from '@/format'
import type { MetricsOverview } from '@/types/metrics'
import type { Offer } from '@/types/offer'

defineProps<{
  /** Return the page of the kit with this name. */
  pageOf: (name: string) => RouteLocationRaw
}>()

const SHORT = 5
const { teams } = useTeams()
const overview = ref<MetricsOverview | null>(null)
const offers = ref<Offer[]>([])

// A failure is not worth an error on this page.
onMounted(() => {
  getOverview('7d')
    .then((figures) => (overview.value = figures))
    .catch(() => {})
  getOffers()
    .then((all) => (offers.value = all))
    .catch(() => {})
})

/** What the user's teams do not have yet, the latest first. */
const newOffers = computed(() =>
  offers.value.filter(
    (offer) =>
      !offer.subscribed_by.length &&
      !teams.value.some((team) => team.id === offer.team.id)
  )
)

const groups = computed(() => {
  const kits = overview.value?.kit_selection ?? []
  const opened = kits
    .filter((kit) => kit.fetched)
    .sort((a, b) => b.fetched - a.fetched)
    .map((kit) => ({ name: kit.kit, note: kit.fetched.toLocaleString() }))
  const missed = kits
    .filter((kit) => kit.fetched_unoffered)
    .map((kit) => ({ name: kit.kit, note: 'missed by search' }))
  const unused = kits
    .filter((kit) => !kit.offered && !kit.fetched)
    .map((kit) => ({ name: kit.kit, note: 'not used' }))
  const searched = !!overview.value?.resolve_health.total_calls
  return [
    { title: 'Most opened this week', kits: opened },
    { title: 'Needs a look', kits: searched ? [...missed, ...unused] : [] },
  ].filter((group) => group.kits.length)
})
</script>

<template>
  <div class="groups">
    <section v-for="group in groups" :key="group.title">
      <h2>{{ group.title }}</h2>
      <ul>
        <li v-for="kit in group.kits.slice(0, SHORT)" :key="kit.name">
          <router-link :to="pageOf(kit.name)" class="text-primary">
            {{ kit.name }}
          </router-link>
          <span class="text-medium-emphasis">{{ kit.note }}</span>
        </li>
      </ul>
    </section>
    <section v-if="newOffers.length" class="offers">
      <h2>Offered by other teams</h2>
      <ul>
        <li v-for="offer in newOffers.slice(0, SHORT)" :key="offer.address">
          <router-link
            :to="teamKitRoute(offer.address, { team: offer.team.id })"
            :title="offer.description"
            class="text-primary"
          >
            {{ offer.address }}
          </router-link>
          <span class="text-medium-emphasis">
            {{ subscribersText(offer.subscribers) }}
          </span>
        </li>
      </ul>
      <router-link
        :to="{ name: 'offers' }"
        class="text-primary d-inline-block mt-1"
      >
        See all offers
      </router-link>
    </section>
  </div>
</template>

<style scoped>
.groups {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 24px 48px;
  margin-top: 28px;
}

ul {
  list-style: none;
  margin: 0;
  padding: 0;
}

li {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 4px 0;
}
</style>
