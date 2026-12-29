<script setup lang="ts">
// The kits and prompts of a space, for people whose agents get them.
import { computed, onMounted } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import { kitRoute, useKits } from '@/composables/useKits'
import { promptRoute, usePrompts } from '@/composables/usePrompts'

const props = defineProps<{ space: string }>()

const { kits, loaded: kitsLoaded, error: kitsError, fetchKits } = useKits()
const {
  prompts,
  loaded: promptsLoaded,
  error: promptsError,
  fetchPrompts,
} = usePrompts()

interface Entry {
  name: string
  space: string
  error: string | null
  mandatory?: boolean
}

function section<T extends Entry>(
  title: string,
  entries: T[],
  route: (entry: T) => RouteLocationRaw
) {
  const own = entries
    .filter(({ space }) => space === props.space)
    .sort((a, b) => a.name.localeCompare(b.name))
  return {
    title,
    id: `space-${title.toLowerCase()}`,
    entries: own.map((entry) => ({
      ...entry,
      to: route(entry),
      mandatory: !!entry.mandatory,
    })),
  }
}

const sections = computed(() => [
  section('Kits', kits.value, kitRoute),
  section('Prompts', prompts.value, promptRoute),
])
const error = computed(() => kitsError.value || promptsError.value)

async function reload(): Promise<void> {
  await Promise.all([fetchKits(), fetchPrompts()])
}
onMounted(reload)
defineExpose({ reload })
</script>

<template>
  <v-alert v-if="error" type="error" :text="error" />
  <template v-else-if="kitsLoaded && promptsLoaded">
    <section
      v-for="{ id, title, entries } in sections"
      :key="id"
      :aria-labelledby="id"
      class="mb-6"
    >
      <h2 :id="id">
        {{ title }}
        <span class="count text-medium-emphasis">{{ entries.length }}</span>
      </h2>
      <ul v-if="entries.length">
        <li v-for="entry in entries" :key="entry.name">
          <span v-if="entry.error !== null" class="text-error">
            {{ entry.name }} cannot be loaded: {{ entry.error }}
          </span>
          <template v-else>
            <router-link :to="entry.to" class="text-primary">{{
              entry.name
            }}</router-link>
            <span v-if="entry.mandatory" class="text-medium-emphasis">
              mandatory</span
            >
          </template>
        </li>
      </ul>
      <p v-else class="text-medium-emphasis">None yet.</p>
    </section>
  </template>
</template>

<style scoped>
.count {
  margin-left: 6px;
  font-size: 14px;
  font-weight: 400;
}

ul {
  columns: 240px;
  column-gap: 32px;
  list-style: none;
  margin: 4px 0 0;
  padding: 0;
}

li {
  break-inside: avoid;
  overflow-wrap: anywhere;
  padding: 3px 0;
}
</style>
