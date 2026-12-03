<script setup lang="ts">
// The searchable list of kits or prompts: the user's private ones first.
import { computed } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

export interface CatalogEntry {
  name: string
  private: boolean
  to: RouteLocationRaw
  /** Shown on hover. */
  description: string
  /** Why the entry cannot be loaded. */
  error?: string | null
  /** Parts of the entry that match the search. */
  hits?: { title: string; to: RouteLocationRaw }[]
}

const props = defineProps<{
  entries: CatalogEntry[]
  /** What the entries are, in the plural: "kits". */
  noun: string
  /** Whether the first load has finished. */
  loaded: boolean
}>()
const emit = defineEmits<{
  /** The user wants to add an entry. */
  create: []
}>()
const search = defineModel<string>('search', { required: true })

const groups = computed(() => {
  const own = props.entries.filter((e) => e.private)
  const shared = props.entries.filter((e) => !e.private)
  return [
    { title: 'Only you', entries: own },
    { title: 'Shared', entries: shared },
  ].filter((group) => group.entries.length)
})
</script>

<template>
  <div class="head">
    <div class="d-flex align-center justify-space-between mb-1">
      <span class="text-medium-emphasis">{{ entries.length }} {{ noun }}</span>
      <v-btn color="primary" @click="emit('create')">New</v-btn>
    </div>
    <v-text-field
      v-model="search"
      :label="`Search ${noun}`"
      type="search"
      single-line
      clearable
    />
  </div>

  <p v-if="loaded && !entries.length" class="px-4 text-medium-emphasis">
    {{ search ? 'Nothing matches your search.' : `There are no ${noun} yet.` }}
  </p>

  <v-list class="pt-0" :aria-label="noun">
    <template v-for="group in groups" :key="group.title">
      <v-list-subheader v-if="groups[0].title === 'Only you'">
        {{ group.title }}
      </v-list-subheader>
      <template v-for="entry in group.entries" :key="entry.name">
        <v-list-item
          v-if="entry.error"
          :title="entry.name"
          :subtitle="`Cannot be loaded: ${entry.error}`"
          prepend-icon="mdi-alert"
          base-color="error"
          lines="three"
        />
        <v-list-item
          v-else
          :to="entry.to"
          :title="entry.name"
          v-tooltip:end="{
            text: entry.description,
            maxWidth: 360,
            openDelay: 400,
          }"
          color="primary"
        />
        <v-list-item
          v-for="hit in entry.hits"
          :key="hit.title"
          :to="hit.to"
          :title="hit.title"
          :active="false"
          class="pl-8 text-medium-emphasis"
        />
      </template>
    </template>
  </v-list>
</template>

<style scoped>
.head {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 12px 12px 8px 16px;
  background: rgb(var(--v-theme-background));
}
</style>
