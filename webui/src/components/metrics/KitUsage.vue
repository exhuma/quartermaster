<script setup lang="ts">
// Which kits searches suggest and agents open, most suggested first.
import { computed, ref } from 'vue'

import ChartCard from '@/components/ChartCard.vue'
import type { KitSelection } from '@/types/metrics'

const props = defineProps<{
  /** The kits of the catalog, most suggested first. */
  kits: KitSelection[]
}>()

const SHORT = 10
const all = ref(false)

const used = computed(() => props.kits.filter((k) => k.offered || k.fetched))
const shown = computed(() =>
  all.value ? used.value : used.value.slice(0, SHORT)
)
</script>

<template>
  <ChartCard
    title="Most suggested kits"
    help="Suggested: how often a search returned the kit. Opened: how often an agent read it. A conversation searches many times and opens a kit once, so the two are not a success rate."
    :empty="!used.length"
  >
    <v-table>
      <thead>
        <tr>
          <th scope="col">Kit</th>
          <th scope="col" class="text-end">Suggested</th>
          <th scope="col" class="text-end">Opened</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="kit in shown" :key="kit.kit">
          <td>
            <router-link
              :to="{ name: 'kit', params: { name: kit.kit } }"
              class="text-primary"
            >
              {{ kit.kit }}
            </router-link>
          </td>
          <td class="text-end">{{ kit.offered.toLocaleString() }}</td>
          <td class="text-end">{{ kit.fetched.toLocaleString() }}</td>
        </tr>
      </tbody>
    </v-table>
    <v-btn
      v-if="used.length > SHORT"
      class="px-0"
      color="primary"
      @click="all = !all"
    >
      {{ all ? 'Show fewer' : `Show all ${used.length}` }}
    </v-btn>
  </ChartCard>
</template>
