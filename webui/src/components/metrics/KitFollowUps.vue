<script setup lang="ts">
// How many of the kits that a search only pointed at were then opened.
import { computed } from 'vue'

import ChartCard from '@/components/ChartCard.vue'
import type { FollowUp, MetricsOverview } from '@/types/metrics'

const props = defineProps<{
  /** What became of the suggested kits, by why they were suggested. */
  kits: MetricsOverview['kit_followups']
}>()

const GROUPS = [
  {
    kind: 'mandatory',
    title: 'Mandatory kits',
    note: 'Agents should open nearly all of these.',
  },
  {
    kind: 'matching',
    title: 'Matching kits',
    note: 'Suggestions: agents skip those that do not fit, so there is no target.',
  },
  {
    kind: 'unsure',
    title: 'Kits for a field the context left open',
    note: 'The agent decides whether its work is in that field.',
  },
] as const

/** Say how many were opened, as a range when some calls were unclear. */
function opened({ listed, opened, maybe_opened }: FollowUp): string {
  const most = opened + maybe_opened
  const count = maybe_opened
    ? `${opened.toLocaleString()} to ${most.toLocaleString()}`
    : opened.toLocaleString()
  return `${count} of ${listed.toLocaleString()} opened`
}

const groups = computed(() =>
  GROUPS.map((group) => ({ ...group, ...props.kits[group.kind] }))
    .filter((group) => group.listed)
    .map((group) => ({
      ...group,
      figure: opened(group),
      shares: [
        { name: 'opened', width: (100 * group.opened) / group.listed },
        { name: 'maybe', width: (100 * group.maybe_opened) / group.listed },
      ].filter((share) => share.width),
    }))
)
const unclear = computed(() => groups.value.some((g) => g.maybe_opened))
const sent = computed(() =>
  Object.values(props.kits).reduce((sum, group) => sum + group.sent, 0)
)
</script>

<template>
  <ChartCard
    title="Suggested kits that agents opened"
    help="Each kit counts once per conversation. Not opened does not mean overlooked: the agent may have decided that the kit does not fit, or know it from elsewhere."
    :empty="!groups.length"
  >
    <div v-for="group in groups" :key="group.kind" class="group">
      <div class="d-flex justify-space-between ga-4">
        <span>{{ group.title }}</span>
        <span class="figure">{{ group.figure }}</span>
      </div>
      <div class="bar" aria-hidden="true">
        <div
          v-for="share in group.shares"
          :key="share.name"
          :class="share.name"
          :style="{ width: `${share.width}%` }"
        />
      </div>
      <p class="text-body-small text-medium-emphasis">{{ group.note }}</p>
    </div>
    <p v-if="unclear" class="text-body-small text-medium-emphasis">
      <span class="maybe key" aria-hidden="true" /> A range: some calls did not
      say which conversation they belong to.
    </p>
    <p v-if="sent" class="text-body-small text-medium-emphasis">
      Not included: {{ sent.toLocaleString() }}
      {{ sent === 1 ? 'kit' : 'kits' }} sent with the search result, with
      nothing left to open.
    </p>
  </ChartCard>
</template>

<style scoped>
.group {
  margin-bottom: 14px;
}

.figure {
  white-space: nowrap;
}

.bar {
  display: flex;
  gap: 2px;
  height: 10px;
  margin: 4px 0;
  overflow: hidden;
  border-radius: 4px;
  background: rgb(var(--v-theme-surface-variant));
}

.opened {
  background: rgb(var(--v-theme-chart-1));
}

.maybe {
  background: repeating-linear-gradient(
    135deg,
    rgb(var(--v-theme-chart-1)) 0 2px,
    transparent 2px 5px
  );
}

.key {
  display: inline-block;
  width: 14px;
  height: 10px;
}
</style>
