<script setup lang="ts">
// One kit an agent would get, with why and from where.
import type { RouteLocationRaw } from 'vue-router'

import MarkdownView from '@/components/MarkdownView.vue'
import { mandatoryFor, sourceSentence } from '@/format'
import type { KitSuggestion } from '@/types/kit'

defineProps<{
  kit: KitSuggestion
  /** The kit's page. */
  to: RouteLocationRaw
}>()

function reason({ reason, mandatory }: KitSuggestion): string {
  return [
    reason.task_match ? 'Matches the task.' : '',
    mandatory ? mandatoryFor(reason.mandatory_by) : '',
  ]
    .filter(Boolean)
    .join(' ')
}
</script>

<template>
  <li>
    <router-link :to="to" class="text-primary name">{{ kit.name }}</router-link>
    <MarkdownView
      :source="kit.description"
      inline
      class="text-medium-emphasis description"
    />
    <span class="why text-medium-emphasis">
      {{ reason(kit) }} {{ sourceSentence(kit.source) }}
    </span>
  </li>
</template>

<style scoped>
li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 18rem);
  grid-template-areas: 'name why' 'description why';
  column-gap: 24px;
  padding: 6px 0;
  border-bottom: 1px solid rgb(var(--v-border-color));
}

.name {
  grid-area: name;
  justify-self: start;
}

.description {
  grid-area: description;
}

.why {
  grid-area: why;
}

@media (max-width: 700px) {
  li {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas: 'name' 'description' 'why';
  }
}
</style>
