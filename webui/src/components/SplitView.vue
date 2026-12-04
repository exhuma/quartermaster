<script setup lang="ts">
// A list with the opened item beside it. On narrow screens only one of the
// two is visible, and `back` leads from the item to the list.
import type { RouteLocationRaw } from 'vue-router'

defineProps<{
  /** Whether an item is open. */
  open: boolean
  /** The route that shows only the list. */
  back: RouteLocationRaw
}>()
</script>

<template>
  <div class="split" :class="{ open }">
    <div class="list"><slot name="list" /></div>
    <section class="item">
      <router-link :to="back" class="back text-primary">Back</router-link>
      <slot />
    </section>
  </div>
</template>

<style scoped>
.split {
  display: grid;
  grid-template-columns: minmax(240px, 320px) minmax(0, 1fr);
  height: calc(100dvh - var(--v-layout-top));
}

.list,
.item {
  overflow-y: auto;
}

.list {
  border-right: 1px solid rgb(var(--v-border-color));
}

.item {
  padding: 16px 20px 40px;
}

.back {
  display: none;
}

@media (max-width: 800px) {
  .split {
    grid-template-columns: minmax(0, 1fr);
  }

  .split.open .list,
  .split:not(.open) .item {
    display: none;
  }

  .back {
    display: inline-block;
    margin-bottom: 8px;
  }
}
</style>
