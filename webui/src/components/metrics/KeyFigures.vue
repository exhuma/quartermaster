<script setup lang="ts">
// The few numbers that tell whether the catalog is used and works.
import { computed } from 'vue'

import FieldHelp from '@/components/FieldHelp.vue'
import type { MetricsOverview } from '@/types/metrics'

const props = defineProps<{
  /** What the server recorded in the selected period. */
  overview: MetricsOverview
}>()

const percent = (share: number) => `${Math.round(share * 100)}%`

const figures = computed(() => {
  const { resolve_health: searches, selection_quality: opened } = props.overview
  const failed = props.overview.tool_latency.reduce((n, t) => n + t.errors, 0)
  const searched = searches.total_calls > 0
  return [
    {
      label: 'Searches',
      value: searches.total_calls.toLocaleString(),
      help: 'How often an agent asked which kits fit its task.',
    },
    {
      label: 'Found no kit',
      value: searched ? percent(searches.clarification_rate) : '–',
      help: 'Searches without a matching kit. If this grows, kits or better summaries are missing.',
    },
    {
      label: 'Opened kits that were suggested',
      value: opened.linked ? percent(opened.recall_proxy) : '–',
      help: 'Of the kits agents opened, how many their search had suggested. The rest were missed by the search.',
    },
    {
      label: 'Tokens per answer',
      value: searched
        ? Math.round(searches.response_tokens_p50).toLocaleString()
        : '–',
      help: 'What a typical search answer takes up in the context of the agent.',
    },
    {
      label: 'Failed calls',
      value: failed.toLocaleString(),
      help: 'Failed calls of all tools. The table of tool calls shows which.',
    },
  ]
})
</script>

<template>
  <dl class="figures">
    <div v-for="figure in figures" :key="figure.label">
      <dt class="text-medium-emphasis">
        {{ figure.label }} <FieldHelp :text="figure.help" />
      </dt>
      <dd class="text-title-large">{{ figure.value }}</dd>
    </div>
  </dl>
</template>

<style scoped>
.figures {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 40px;
}

.figures dd {
  margin: 0;
}
</style>
