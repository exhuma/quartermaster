<script setup lang="ts">
// How a source is doing: what happens now, what came out, what is wrong.
import { computed } from 'vue'

import { formatDateTime } from '@/format'
import type { Source } from '@/types/source'

const props = defineProps<{ source: Source }>()

const files = computed(() =>
  props.source.files === 1 ? '1 file' : `${props.source.files} files`
)
const result = computed(() => {
  const { last_status, last_sync_at, last_success_at } = props.source
  if (last_status === 'never') return 'Not read yet'
  if (last_status !== 'failed') {
    return `${files.value}, read ${formatDateTime(last_sync_at)}`
  }
  const kept = last_success_at
    ? ` The ${files.value} of ${formatDateTime(last_success_at)} stay.`
    : ''
  return `Could not be read ${formatDateTime(last_sync_at)}.${kept}`
})
const activity = computed(() => {
  if (props.source.activity === 'running') return 'Being read now…'
  if (props.source.activity === 'idle') return ''
  return props.source.waiting_for_runner ? '' : 'Waiting for a runner…'
})
const problems = computed(() => props.source.problems)
</script>

<template>
  <div role="status">
    <v-icon
      v-if="problems.length || source.last_status === 'failed'"
      icon="mdi-alert"
      size="small"
      :color="source.last_status === 'failed' ? 'error' : 'warning'"
    />
    {{ result }}
    <template v-if="activity"> · {{ activity }}</template>
    <p v-if="source.waiting_for_runner" class="text-warning">
      No runner has taken it for minutes. Either none is online, or the
      configuration of the runner does not list this server or folder for the
      space.
    </p>
  </div>
  <details
    v-if="problems.length"
    :open="source.last_status === 'failed' || undefined"
  >
    <summary>
      {{
        problems.length === 1 ? 'One problem' : `${problems.length} problems`
      }}
    </summary>
    <ul>
      <li v-for="(problem, index) in problems" :key="index">
        <code v-if="problem.subject">{{ problem.subject }}</code>
        {{ problem.message }}
      </li>
    </ul>
  </details>
</template>

<style scoped>
summary {
  cursor: pointer;
}

ul {
  margin: 0;
  padding-left: 20px;
}

li {
  overflow-wrap: anywhere;
}
</style>
