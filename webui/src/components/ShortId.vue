<script setup lang="ts">
// A technical id, shortened. Hovering shows all of it, clicking copies it.
import { ref } from 'vue'

const props = defineProps<{ id: string }>()
const copied = ref(false)

async function copy(): Promise<void> {
  await navigator.clipboard.writeText(props.id)
  copied.value = true
  setTimeout(() => (copied.value = false), 2000)
}
</script>

<template>
  <button
    type="button"
    class="font-mono text-medium-emphasis"
    :title="id"
    :aria-label="`Copy id ${id}`"
    @click="copy"
  >
    {{ copied ? 'copied' : id.length > 10 ? `${id.slice(0, 8)}…` : id }}
  </button>
</template>

<style scoped>
button {
  background: none;
  border: 0;
  padding: 0;
  cursor: pointer;
}
</style>
