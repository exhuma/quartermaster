<script setup lang="ts">
// A short look at how the kits were used in the last 7 days. A part without
// anything to show is left out: the Metrics page
// explains why there are no figures.
import { computed, onMounted, ref } from 'vue'

import { kitRoute } from '@/composables/useKits'
import { getOverview } from '@/composables/useMetrics'
import type { MetricsOverview } from '@/types/metrics'

const SHORT = 5
const overview = ref<MetricsOverview | null>(null)

// A failure is not worth an error on this page.
onMounted(() => {
  getOverview('7d')
    .then((figures) => (overview.value = figures))
    .catch(() => {})
})

const groups = computed(() => {
  const kits = overview.value?.kit_selection ?? []
  const opened = kits
    .filter((kit) => kit.fetched)
    .sort((a, b) => b.fetched - a.fetched)
    .map((kit) => ({ kit, note: kit.fetched.toLocaleString() }))
  const missed = kits
    .filter((kit) => kit.fetched_unoffered)
    .map((kit) => ({ kit, note: 'missed by search' }))
  const unused = kits
    .filter((kit) => !kit.offered && !kit.fetched)
    .map((kit) => ({ kit, note: 'not used' }))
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
        <li
          v-for="{ kit, note } in group.kits.slice(0, SHORT)"
          :key="kit.address"
        >
          <router-link :to="kitRoute(kit)" class="text-primary">
            {{ kit.address }}
          </router-link>
          <span class="note text-medium-emphasis">{{ note }}</span>
        </li>
      </ul>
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
  overflow-wrap: anywhere;
}

.note {
  flex: none;
}
</style>
