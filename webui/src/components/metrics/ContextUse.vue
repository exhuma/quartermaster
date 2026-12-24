<script setup lang="ts">
// How often agents say what their work is about, and what that leaves out.
import { computed } from 'vue'

import ChartCard from '@/components/ChartCard.vue'
import type { ContextUse } from '@/types/metrics'

const props = defineProps<{
  /** What the contexts of the period did. */
  use: ContextUse
}>()

const share = (part: number, whole: number) =>
  `${part.toLocaleString()} of ${whole.toLocaleString()}`

const figures = computed(() => {
  const { calls, given, left_out, asked_again, skipped } = props.use
  return [
    { label: 'Searches with a context', value: share(given, calls) },
    {
      label: 'Of these, kits left out',
      value: share(left_out, given),
      hidden: !given,
    },
    {
      label: 'Then asked again with another context',
      value: share(asked_again, left_out),
      hidden: !left_out,
    },
    {
      label: 'Not judged, so nothing was left out',
      value: share(skipped, given),
      hidden: !skipped,
    },
  ].filter((figure) => !figure.hidden)
})
</script>

<template>
  <ChartCard
    title="What the context left out"
    help="Agents say what their work is about, and kits made for other fields are left out. If agents often ask again with another context, the description of a field may be too narrow."
    :empty="!use.calls"
  >
    <dl>
      <div
        v-for="figure in figures"
        :key="figure.label"
        class="d-flex justify-space-between ga-4"
      >
        <dt>{{ figure.label }}</dt>
        <dd>{{ figure.value }}</dd>
      </div>
    </dl>
    <v-table v-if="use.domains.length" class="mt-3">
      <thead>
        <tr>
          <th scope="col">Field</th>
          <th scope="col" class="text-end">Fits</th>
          <th scope="col" class="text-end">Unclear</th>
          <th scope="col" class="text-end">Left out</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="field in use.domains" :key="field.domain">
          <td>{{ field.domain }}</td>
          <td class="text-end">{{ field.fits.toLocaleString() }}</td>
          <td class="text-end">{{ field.unclear.toLocaleString() }}</td>
          <td class="text-end">{{ field.left_out.toLocaleString() }}</td>
        </tr>
      </tbody>
    </v-table>
  </ChartCard>
</template>

<style scoped>
dd {
  margin: 0;
  white-space: nowrap;
}
</style>
