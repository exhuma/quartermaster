<script setup lang="ts">
// The main pages in the app bar. Pages that do not fit go into "More".
import { computed } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import OverflowNav from '@trellis/OverflowNav.vue'

export interface NavEntry {
  title: string
  to: RouteLocationRaw
  /** Names of the routes that mark this entry as open. */
  pages: string[]
}

const props = defineProps<{
  /** All entries, the most important first: the last ones move out first. */
  entries: NavEntry[]
  /** Name of the open route. */
  page: string
}>()

const current = computed(() =>
  props.entries.find(({ pages }) => pages.includes(props.page))
)
</script>

<template>
  <OverflowNav
    class="app-nav"
    aria-label="Main"
    :entries="entries"
    :current="current"
  >
    <template #entry="{ entry, current: isCurrent }">
      <router-link :to="entry.to" class="entry" :class="{ current: isCurrent }">
        {{ entry.title }}
      </router-link>
    </template>
    <template #more="{ entries: hidden }">
      <v-menu>
        <template #activator="{ props: activator }">
          <button v-bind="activator" type="button" class="entry">
            More<v-icon icon="mdi-chevron-down" size="18" />
          </button>
        </template>
        <v-list>
          <v-list-item
            v-for="entry in hidden"
            :key="entry.title"
            :title="entry.title"
            :to="entry.to"
          />
        </v-list>
      </v-menu>
    </template>
  </OverflowNav>
</template>

<style scoped>
.app-nav {
  gap: 20px;
}

.entry {
  display: flex;
  align-items: center;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  line-height: 44px;
  opacity: var(--v-medium-emphasis-opacity);
  text-decoration: none;
  cursor: pointer;
}

.entry:hover,
.entry[aria-expanded='true'],
.entry.current {
  opacity: 1;
}

.entry.current {
  font-weight: 600;
  box-shadow: inset 0 -2px rgb(var(--v-theme-primary));
}

@media (max-width: 600px) {
  .app-nav {
    gap: 14px;
    margin-left: 12px;
  }
}
</style>
