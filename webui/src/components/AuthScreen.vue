<script setup lang="ts">
// Stands in for a page while the user cannot see it: signed out, refused, or
// the identity provider does not answer.
defineProps<{ title: string; text: string; problem?: boolean }>()
</script>

<template>
  <section class="page text-center" :role="problem ? 'alert' : undefined">
    <h1 class="mt-12">{{ title }}</h1>
    <p class="mt-2 mb-6 text-medium-emphasis">{{ text }}</p>
    <slot />
  </section>
</template>
