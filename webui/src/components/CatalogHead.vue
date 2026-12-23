<script setup lang="ts">
// The top of a list of kits or prompts: how many there are, the button to add
// one and the search field.
defineProps<{
  count: number
  /** What the entries are, in the plural: "kits". */
  noun: string
}>()
const emit = defineEmits<{
  /** The user wants to add an entry. */
  create: []
}>()
const search = defineModel<string>('search', { required: true })
</script>

<template>
  <div class="head">
    <div class="d-flex align-center justify-space-between mb-1">
      <span class="text-medium-emphasis">{{ count }} {{ noun }}</span>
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
