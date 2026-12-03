<script setup lang="ts">
import CopyButton from '@/components/CopyButton.vue'

defineProps<{
  code: string
  /** The file the code belongs into. */
  file?: string
}>()
</script>

<template>
  <div class="snippet border rounded-sm bg-surface">
    <div class="d-flex align-start justify-space-between">
      <!-- Long files start closed: they are there to be copied. -->
      <details v-if="file" :open="code.split('\n').length < 16">
        <summary class="font-mono">{{ file }}</summary>
        <pre>{{ code }}</pre>
      </details>
      <pre v-else>{{ code }}</pre>
      <CopyButton :text="code" />
    </div>
  </div>
</template>

<style scoped>
.snippet {
  padding: 6px 6px 6px 12px;
  margin-top: 8px;
}

details,
pre {
  min-width: 0;
}

summary {
  cursor: pointer;
  padding: 2px 0;
}

pre {
  padding: 4px 0;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
