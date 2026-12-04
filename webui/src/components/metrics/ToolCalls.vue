<script setup lang="ts">
// How often agents call each tool, and whether it fails or is slow.
import ChartCard from '@/components/ChartCard.vue'
import type { ToolLatency } from '@/types/metrics'

defineProps<{
  /** One entry per tool, most called first. */
  tools: ToolLatency[]
}>()

const ms = (value: number) => `${Math.round(value).toLocaleString()} ms`
</script>

<template>
  <ChartCard
    title="Tool calls"
    help="Usual: half of the calls are faster. Slow: only one call in twenty takes longer."
    :empty="!tools.length"
  >
    <v-table>
      <thead>
        <tr>
          <th scope="col">Tool</th>
          <th scope="col" class="text-end">Calls</th>
          <th scope="col" class="text-end">Failed</th>
          <th scope="col" class="text-end">Usual</th>
          <th scope="col" class="text-end">Slow</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="tool in tools" :key="tool.tool">
          <td>{{ tool.tool }}</td>
          <td class="text-end">{{ tool.calls.toLocaleString() }}</td>
          <td
            class="text-end"
            :class="{ 'text-error font-weight-bold': tool.errors }"
          >
            {{ tool.errors.toLocaleString() }}
          </td>
          <td class="text-end">{{ ms(tool.p50_ms) }}</td>
          <td class="text-end">{{ ms(tool.p95_ms) }}</td>
        </tr>
      </tbody>
    </v-table>
  </ChartCard>
</template>
