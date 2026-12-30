<script setup lang="ts">
// Kits that probably need a better summary, or can go.
import { computed } from 'vue'

import type { KitSelection } from '@/types/metrics'
import ChartCard from '@/components/ChartCard.vue'
import { kitRoute } from '@/composables/useKits'

const props = defineProps<{
  /** The kits of the user. */
  kits: KitSelection[]
}>()

const groups = computed(() =>
  [
    {
      title: 'Never used',
      help: 'No search suggested these kits and no agent opened them. Retire them, or say in their summary which tasks they are for.',
      kits: props.kits.filter((k) => !k.offered && !k.fetched),
    },
    {
      title: 'Missed by search',
      help: 'Agents opened these kits although their search had not suggested them. Add the missing tasks to the summary.',
      kits: props.kits.filter((k) => k.fetched_unoffered),
    },
  ].filter((group) => group.kits.length)
)
</script>

<template>
  <ChartCard
    v-for="group in groups"
    :key="group.title"
    :title="`${group.title}: ${group.kits.length}`"
    :help="group.help"
  >
    <ul class="names">
      <li v-for="kit in group.kits" :key="kit.address">
        <router-link :to="kitRoute(kit)" class="text-primary">
          {{ kit.address }}
        </router-link>
      </li>
    </ul>
  </ChartCard>
</template>

<style scoped>
.names {
  overflow-wrap: anywhere;
  columns: 220px;
  list-style: none;
  margin: 0;
  padding: 0;
}
</style>
