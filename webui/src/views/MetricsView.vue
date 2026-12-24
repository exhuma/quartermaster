<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useTheme } from 'vuetify'

import BaseChart from '@/components/BaseChart.vue'
import ChartCard from '@/components/ChartCard.vue'
import ContextUse from '@/components/metrics/ContextUse.vue'
import KeyFigures from '@/components/metrics/KeyFigures.vue'
import KitFollowUps from '@/components/metrics/KitFollowUps.vue'
import KitReview from '@/components/metrics/KitReview.vue'
import KitUsage from '@/components/metrics/KitUsage.vue'
import ToolCalls from '@/components/metrics/ToolCalls.vue'
import { useMetrics } from '@/composables/useMetrics'
import { searchesOption } from './metricsCharts'

const { overview, error, window, fetchMetrics, setWindow } = useMetrics()
const theme = useTheme()

onMounted(fetchMetrics)

const searched = computed(() => !!overview.value?.resolve_health.total_calls)
const unused = computed(
  () => !searched.value && !overview.value?.tool_latency.length
)

const chart = computed(
  () =>
    overview.value &&
    searchesOption(
      overview.value,
      theme.current.value.colors as unknown as Record<string, string>
    )
)
</script>

<template>
  <div class="page">
    <header class="d-flex flex-wrap align-center ga-4 mb-4">
      <h1>Metrics</h1>
      <v-btn-toggle
        :model-value="window"
        mandatory
        variant="outlined"
        divided
        density="compact"
        aria-label="Period"
        @update:model-value="setWindow"
      >
        <v-btn value="24h">24 hours</v-btn>
        <v-btn value="7d">7 days</v-btn>
        <v-btn value="30d">30 days</v-btn>
      </v-btn-toggle>
      <span v-if="overview?.meta.store_enabled" class="text-medium-emphasis">
        Usage is kept for {{ overview.meta.retention_days }} days.
      </span>
    </header>

    <v-alert
      v-if="error"
      type="error"
      title="The usage figures did not load"
      :text="error"
    >
      <template #append>
        <v-btn @click="fetchMetrics">Try again</v-btn>
      </template>
    </v-alert>
    <p v-else-if="!overview" class="text-medium-emphasis">Loading…</p>
    <p v-else-if="!overview.meta.store_enabled">
      This server does not record usage. To turn it on, set
      <code>QM_METRICS_LOCAL_ENABLED=true</code>.
    </p>
    <p v-else-if="unused">No agent has used this server in this period.</p>
    <template v-else>
      <KeyFigures :overview="overview" />
      <div class="columns">
        <div>
          <KitFollowUps v-if="searched" :kits="overview.kit_followups" />
          <KitUsage :kits="overview.kit_selection" />
          <KitReview v-if="searched" :kits="overview.kit_selection" />
        </div>
        <div>
          <ChartCard
            title="Searches over time"
            help="How often agents asked which kits fit their task."
            :empty="!searched"
          >
            <BaseChart v-if="chart" :option="chart" />
          </ChartCard>
          <ContextUse v-if="searched" :use="overview.context_use" />
          <ToolCalls :tools="overview.tool_latency" />
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.columns {
  display: grid;
  gap: 32px 48px;
  margin-top: 28px;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 420px), 1fr));
}

.columns > div {
  display: flex;
  flex-direction: column;
  gap: 32px;
  min-width: 0;
}

/* Tables lie flat on the page, their edges in line with the headings. */
.columns :deep(.v-table) {
  --v-table-header-height: 32px;
  --v-table-row-height: 30px;
  background: none;
}

.columns :deep(:is(th, td)) {
  padding: 0 0 0 16px;
  white-space: nowrap;
}

.columns :deep(:is(th, td):first-child) {
  padding-left: 0;
}
</style>
