<script setup lang="ts">
// Copies a text and says so.
import { ref } from 'vue'

const props = defineProps<{ text: string }>()
const label = ref('Copy')

async function copy(): Promise<void> {
  try {
    await navigator.clipboard.writeText(props.text)
    label.value = 'Copied'
  } catch {
    label.value = 'Copying failed'
  }
  setTimeout(() => (label.value = 'Copy'), 2000)
}
</script>

<template>
  <v-btn aria-live="polite" @click="copy">{{ label }}</v-btn>
</template>
