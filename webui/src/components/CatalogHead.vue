<script setup lang="ts">
// The top of a list of kits or prompts: how many there are and the search
// field.
defineProps<{
  count: number
  /** What the entries are, in the plural: "kits". */
  noun: string
}>()
const search = defineModel<string>('search', { required: true })
</script>

<template>
  <div class="head">
    <p class="text-medium-emphasis mb-1">{{ count }} {{ noun }}</p>
    <v-text-field
      v-model="search"
      :label="`Search ${noun}`"
      type="search"
      single-line
      clearable
    />
  </div>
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
