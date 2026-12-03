<script setup lang="ts">
// A titled chart, with its explanation behind the info icon.
import FieldHelp from '@/components/FieldHelp.vue'

defineProps<{
  title: string
  /** What the chart shows and how to read it, in a sentence or two. */
  help: string
  /** Whether there is nothing to draw yet. */
  empty?: boolean
}>()
</script>

<template>
  <section>
    <h2 class="mb-2">{{ title }} <FieldHelp :text="help" /></h2>
    <p v-if="empty" class="text-medium-emphasis">
      No data for this period yet.
    </p>
    <slot v-else />
  </section>
</template>
