<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useTheme } from 'vuetify'

import BaseChart from '@/components/BaseChart.vue'
import ChartCard from '@/components/ChartCard.vue'
import { useMetrics } from '@/composables/useMetrics'
import type { MetricsGranularity, MetricsWindow } from '@/types/metrics'
import {
  catalogGrowthOption,
  fetchRankOption,
  heatmapOption,
  kitSelectionOption,
  palette,
  pieOption,
  type TimeBounds,
  tokensOption,
  toolLatencyOption,
} from './metricsCharts'

const {
  overview,
  error,
  window,
  granularity,
  fetchMetrics,
  setWindow,
  setGranularity,
} = useMetrics()
const theme = useTheme()
// Vuetify types colours as string | number | <colour object>, but at runtime
// these theme tokens are hex strings; coerce to the plain map the builders use.
const colors = computed(
  () => theme.current.value.colors as unknown as Record<string, string>
)
const pal = computed(() => palette(colors.value))

const windows: { value: MetricsWindow; label: string }[] = [
  { value: '24h', label: '24 hours' },
  { value: '7d', label: '7 days' },
  { value: '30d', label: '30 days' },
]

const WINDOW_SECONDS: Record<MetricsWindow, number> = {
  '24h': 86_400,
  '7d': 604_800,
  '30d': 2_592_000,
}

// Grey out picker options the server can't actually satisfy (e.g. 30d when
// retention is configured below 30 days), instead of letting them silently
// return retention-capped data indistinguishable from a shorter window.
// Undefined retention (no payload yet) means "don't disable anything yet".
const windowOptions = computed(() => {
  const retention = overview.value?.meta.retention_days
  return windows.map((w) => {
    const requiredDays = WINDOW_SECONDS[w.value] / 86_400
    const disabled = retention !== undefined && requiredDays > retention
    return {
      ...w,
      disabled,
      tooltip: disabled
        ? `Needs ${requiredDays}-day retention; server keeps ${retention} days.`
        : undefined,
    }
  })
})

// Epoch-ms window the time-series x-axes should span, so the selected timespan
// always shows (even sparse) instead of collapsing to the data extent. Mirror
// the server's retention cap (min(window, retention)); undefined until the
// first payload arrives.
const timeBounds = computed<TimeBounds | undefined>(() => {
  const meta = overview.value?.meta
  if (!meta) {
    return undefined
  }
  const end = meta.generated_at * 1000
  const capped = Math.min(
    WINDOW_SECONDS[window.value],
    meta.retention_days * 86_400
  )
  return { min: end - capped * 1000, max: end }
})

onMounted(fetchMetrics)

// The OTLP export state is shown as a chip purely for context — this whole
// view reads the local store, so it is populated regardless of OTEL health.
const otelChip = computed(() => {
  const status = overview.value?.meta.otel_status ?? 'unknown'
  const map: Record<string, { color: string; text: string }> = {
    exporting: { color: 'success', text: 'OTEL: exporting' },
    inert: { color: 'grey', text: 'OTEL: not configured' },
    failing: { color: 'error', text: 'OTEL: export failing' },
    configured: { color: 'warning', text: 'OTEL: configured' },
    unknown: { color: 'grey', text: 'OTEL: unknown' },
  }
  return map[status] ?? map.unknown
})

const percent = (ratio: number | undefined): string =>
  `${Math.round((ratio ?? 0) * 100)}%`

// Chart options — safe to build from empty data (the builders handle it); the
// ChartCard `empty` flags below decide whether to render or show the hint.
const quality = computed(() => overview.value?.selection_quality)
const fetchRanks = computed(() =>
  fetchRankOption(quality.value?.by_rank ?? {}, colors.value)
)
const kitSelection = computed(() =>
  kitSelectionOption(overview.value?.kit_selection ?? [], colors.value)
)
const neverOffered = computed(
  () =>
    (overview.value?.kit_selection ?? []).filter((r) => r.offered === 0).length
)
const tokens = computed(() =>
  tokensOption(
    overview.value?.tokens_timeseries ?? [],
    colors.value,
    granularity.value,
    timeBounds.value
  )
)
const structural = computed(() =>
  heatmapOption(
    overview.value?.structural_overlap ?? { kits: [], cells: [] },
    colors.value,
    'structural'
  )
)
const behavioural = computed(() =>
  heatmapOption(
    overview.value?.co_occurrence ?? { kits: [], cells: [] },
    colors.value,
    'behavioural'
  )
)
const engineMix = computed(() =>
  pieOption(overview.value?.resolve_health.engine_mix ?? {}, pal.value)
)
const rerankMix = computed(() =>
  pieOption(overview.value?.resolve_health.rerank_mix ?? {}, pal.value)
)
const toolLatency = computed(() =>
  toolLatencyOption(overview.value?.tool_latency ?? [], colors.value)
)
const catalogGrowth = computed(() =>
  catalogGrowthOption(
    overview.value?.catalog_growth ?? { catalog: [], delivered: [] },
    pal.value,
    granularity.value,
    timeBounds.value
  )
)

const health = computed(() => overview.value?.resolve_health)
</script>

<template>
  <v-container fluid>
    <div class="d-flex align-center flex-wrap mb-4 ga-3">
      <h1 class="text-h5 font-weight-medium">Metrics</h1>
      <v-chip :color="otelChip.color" size="small" variant="tonal">
        {{ otelChip.text }}
      </v-chip>
      <v-spacer />
      <v-btn-toggle
        :model-value="window"
        mandatory
        density="comfortable"
        variant="outlined"
        divided
        @update:model-value="(w) => setWindow(w as MetricsWindow)"
      >
        <v-tooltip
          v-for="w in windowOptions"
          :key="w.value"
          :disabled="!w.disabled"
          :text="w.tooltip"
          location="bottom"
        >
          <template #activator="{ props: tooltipProps }">
            <v-btn
              v-bind="tooltipProps"
              :value="w.value"
              :disabled="w.disabled"
            >
              {{ w.label }}
            </v-btn>
          </template>
        </v-tooltip>
      </v-btn-toggle>
      <v-switch
        :model-value="granularity"
        true-value="1h"
        false-value="1d"
        :label="granularity === '1h' ? 'Hourly' : 'Daily'"
        color="primary"
        density="compact"
        hide-details
        class="flex-grow-0"
        @update:model-value="
          (g) => setGranularity((g ?? '1d') as MetricsGranularity)
        "
      />
      <v-btn
        icon="mdi-refresh"
        variant="text"
        aria-label="Refresh"
        @click="fetchMetrics()"
      />
    </div>

    <v-alert
      v-if="error"
      type="error"
      variant="tonal"
      class="mb-4"
      :text="error"
    />

    <p class="text-body-2 text-medium-emphasis mb-4">
      A short, always-on rolling window ({{
        overview?.meta.retention_days ?? 7
      }}
      days) kept locally so it survives restarts and works even when OTEL is
      down. For long-term history, use your OTEL/Grafana stack.
    </p>

    <v-row>
      <v-col cols="12">
        <ChartCard
          title="Selection quality"
          what-it-shows="Whether resolves offer the kits agents go on to fetch. A fetch (get_kit, a skill file read, skills/get) is linked to the newest resolve of the same session — or, without a session, the same caller within 30 minutes — that offered the kit. The recall proxy is the share of linked fetches whose kit was offered; a miss is a kit fetched without being offered. The bars count offered fetches by the rank the kit was offered at."
          how-to-read="A high recall proxy with most fetches at rank 1 means the inlined top kit is usually the right one. Misses point at kits whose descriptions do not match the tasks they serve (see the per-kit chart). Unlinked fetches (no session, no signed-in caller) are left out."
          :empty="(quality?.fetches ?? 0) === 0"
        >
          <v-row>
            <v-col cols="12" md="5" class="d-flex flex-column justify-center">
              <div class="d-flex ga-6 flex-wrap">
                <div>
                  <div class="text-h5">
                    {{ percent(quality?.recall_proxy) }}
                  </div>
                  <div class="text-caption text-medium-emphasis">
                    recall proxy
                  </div>
                </div>
                <div>
                  <div class="text-h5">{{ quality?.missed ?? 0 }}</div>
                  <div class="text-caption text-medium-emphasis">
                    fetched, not offered
                  </div>
                </div>
                <div>
                  <div class="text-h5">
                    {{ quality?.linked ?? 0 }} / {{ quality?.fetches ?? 0 }}
                  </div>
                  <div class="text-caption text-medium-emphasis">
                    fetches linked
                  </div>
                </div>
              </div>
            </v-col>
            <v-col cols="12" md="7">
              <BaseChart :option="fetchRanks" :height="220" />
            </v-col>
          </v-row>
        </ChartCard>
      </v-col>

      <v-col cols="12" md="6">
        <ChartCard
          title="Offered vs fetched per kit"
          :what-it-shows="`How often resolves offered each kit, and how often agents then fetched it — after an offer, or without one. Every catalog kit is listed; ${neverOffered} were never offered in this window.`"
          how-to-read="Offered often but never fetched: the kit is picked for tasks it does not help with. Fetched but not offered: its description misses the tasks it serves. Never offered: retire it, or make its summary say what it is for."
          :empty="(overview?.kit_selection.length ?? 0) === 0"
        >
          <BaseChart :option="kitSelection" :height="420" />
        </ChartCard>
      </v-col>

      <v-col cols="12" md="6">
        <ChartCard
          title="Response tokens"
          what-it-shows="Tokens of the resolve_kits responses sent to clients: the mean per resolve and the largest response in each bucket."
          how-to-read="Lower is better: it is the client context each resolve costs. A climbing mean with a flat catalog means responses got heavier (a larger limit, or longer always-load sections)."
          :empty="(overview?.tokens_timeseries.length ?? 0) === 0"
        >
          <BaseChart :option="tokens" :height="420" />
        </ChartCard>
      </v-col>

      <v-col cols="12" md="6">
        <ChartCard
          title="Kit overlap — by description"
          what-it-shows="How similar two kits' descriptions are (the words of their name, summary, and section titles and glosses). Always available, even before any usage."
          how-to-read="A bright off-diagonal cell means two kits describe very similar work: they compete for the same tasks, or are redundant. Dark means they are distinct."
          :empty="(overview?.structural_overlap.kits.length ?? 0) < 2"
        >
          <BaseChart :option="structural" :height="380" />
        </ChartCard>
      </v-col>

      <v-col cols="12" md="6">
        <ChartCard
          title="Kit overlap — by real usage"
          what-it-shows="How often two kits are offered together in the same resolve (always-select kits left out)."
          how-to-read="Cross-reference with the chart on the left. Bright in BOTH → likely redundant (merge them). Bright here but dark on the left → complementary kits that form a natural bundle (a good synergy)."
          :empty="(overview?.co_occurrence.kits.length ?? 0) < 2"
        >
          <BaseChart :option="behavioural" :height="380" />
        </ChartCard>
      </v-col>

      <v-col cols="12">
        <ChartCard
          title="Selection health"
          what-it-shows="How the resolver made its choices: which selection engine ran, how often a response asked to clarify the task, how many candidates retrieval found and kits a response offered, and what the LLM rerank did (changed the order, kept it, or failed and fell back) and how long it took."
          how-to-read="Mostly 'bm25' engine means embeddings are unavailable. A high clarification rate means tasks the catalog does not describe — sharpen kit summaries or add kits. Many rerank failures or a slow p95 point at the LLM backend."
          :empty="(health?.total_calls ?? 0) === 0"
        >
          <v-row>
            <v-col cols="12" sm="6" md="3">
              <div class="text-caption text-medium-emphasis mb-1">
                Engine mix
              </div>
              <BaseChart :option="engineMix" :height="200" />
            </v-col>
            <v-col cols="12" sm="6" md="3">
              <div class="text-caption text-medium-emphasis mb-1">
                Rerank outcomes
              </div>
              <BaseChart :option="rerankMix" :height="200" />
            </v-col>
            <v-col cols="12" md="6" class="d-flex flex-column justify-center">
              <div class="d-flex ga-6 flex-wrap">
                <div>
                  <div class="text-h5">{{ health?.total_calls ?? 0 }}</div>
                  <div class="text-caption text-medium-emphasis">
                    resolve calls
                  </div>
                </div>
                <div>
                  <div class="text-h5">
                    {{ percent(health?.clarification_rate) }}
                  </div>
                  <div class="text-caption text-medium-emphasis">
                    asked to clarify
                  </div>
                </div>
                <div>
                  <div class="text-h5">
                    {{ health?.candidates_p50 ?? 0 }} →
                    {{ health?.kits_p50 ?? 0 }}
                  </div>
                  <div class="text-caption text-medium-emphasis">
                    median candidates → kits
                  </div>
                </div>
                <div>
                  <div class="text-h5">
                    {{ Math.round(health?.response_tokens_p95 ?? 0) }}
                  </div>
                  <div class="text-caption text-medium-emphasis">
                    p95 response tokens
                  </div>
                </div>
                <div>
                  <div class="text-h5">
                    {{ Math.round(health?.rerank_p95_ms ?? 0) }} ms
                  </div>
                  <div class="text-caption text-medium-emphasis">
                    p95 rerank latency
                  </div>
                </div>
              </div>
            </v-col>
          </v-row>
        </ChartCard>
      </v-col>

      <v-col cols="12" md="6">
        <ChartCard
          title="Tool latency & errors"
          what-it-shows="For each MCP tool, its typical (p50) and slow-case (p95) response time in milliseconds."
          how-to-read="p50 is the everyday experience; p95 is the slow tail. A large gap between them means occasional slow calls worth investigating."
          :empty="(overview?.tool_latency.length ?? 0) === 0"
        >
          <BaseChart :option="toolLatency" :height="320" />
        </ChartCard>
      </v-col>

      <v-col cols="12" md="6">
        <ChartCard
          title="Catalog growth vs response tokens"
          what-it-shows="Total kit tokens in the catalog (filled area) against the tokens resolve responses carried (dashed line), per bucket."
          how-to-read="The point of on-demand loading: the catalog can keep growing (area rises) while responses stay flat (the dashed line doesn't climb with it)."
          :empty="(overview?.catalog_growth.catalog.length ?? 0) === 0"
        >
          <BaseChart :option="catalogGrowth" :height="320" />
        </ChartCard>
      </v-col>
    </v-row>
  </v-container>
</template>
