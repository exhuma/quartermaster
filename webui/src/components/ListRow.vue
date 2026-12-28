<script setup lang="ts">
// One row of a `ListSection`: a thing, what holds for it, and what can be done.
import type { RouteLocationRaw } from 'vue-router'

defineProps<{
  title: string
  /** Its page; none for something that cannot be opened. */
  to?: RouteLocationRaw
  /** Shown on hover. */
  description?: string
  /** Why the last action on the row failed. */
  error?: string
}>()
defineSlots<{
  /** What holds for it. */
  default(): unknown
  /** The button of the row. */
  action?(): unknown
}>()
</script>

<template>
  <!-- Takes the focus when the row was just changed. -->
  <li tabindex="-1">
    <router-link v-if="to" :to="to" :title="description" class="title">
      {{ title }}
    </router-link>
    <span v-else class="title">{{ title }}</span>
    <div class="about text-medium-emphasis">
      <slot />
      <p v-if="error" class="text-error" role="alert">{{ error }}</p>
    </div>
    <div class="action"><slot name="action" /></div>
  </li>
</template>

<style scoped>
li {
  display: grid;
  grid-template-columns: minmax(0, 5fr) minmax(0, 7fr) minmax(116px, auto);
  grid-template-areas: 'title about action';
  align-items: center;
  column-gap: 16px;
  min-height: 34px;
  border-bottom: 1px solid rgb(var(--v-border-color));
}

.title {
  grid-area: title;
  color: inherit;
  text-decoration: none;
  overflow-wrap: anywhere;
}

a.title:hover {
  text-decoration: underline;
}

.about {
  grid-area: about;
  padding-block: 4px;
}

.action {
  grid-area: action;
  justify-self: end;
}

@media (max-width: 600px) {
  li {
    grid-template-columns: minmax(0, 1fr) auto;
    grid-template-areas: 'title action' 'about action';
    padding-block: 4px;
  }

  .about {
    padding-block: 0;
  }
}
</style>
