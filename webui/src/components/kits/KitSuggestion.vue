<script setup lang="ts">
// One kit an agent would get, with why and from where.
import MarkdownView from '@/components/MarkdownView.vue'
import { kitRoute } from '@/composables/useKits'
import { spaceName } from '@/composables/useSpaces'
import type { KitSuggestion } from '@/types/kit'

defineProps<{ kit: KitSuggestion }>()
</script>

<template>
  <li>
    <router-link :to="kitRoute(kit)" class="text-primary name">{{
      kit.address
    }}</router-link>
    <MarkdownView
      :source="kit.description"
      inline
      class="text-medium-emphasis description"
    />
    <span class="why text-medium-emphasis">
      {{ kit.task_match ? 'Matches the task.' : '' }}
      {{ kit.mandatory ? 'Mandatory.' : '' }}
      From {{ spaceName(kit.space) }}.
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
  overflow-wrap: anywhere;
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
