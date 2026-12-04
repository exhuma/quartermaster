<script setup lang="ts">
// A short look at how the kits were used in the last 7 days. It shows nothing
// when there are no figures: the Metrics page explains why.
import { computed, onMounted, ref } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { getOverview } from '@/composables/useMetrics'
import type { MetricsOverview } from '@/types/metrics'

defineProps<{
  /** Return the page of the kit with this name. */
  pageOf: (name: string) => RouteLocationRaw
}>()

const SHORT = 5
const overview = ref<MetricsOverview | null>(null)

onMounted(async () => {
  try {
    overview.value = await getOverview('7d')
  } catch {
    // Not worth an error on this page.
  }
})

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
