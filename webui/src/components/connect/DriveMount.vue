<script setup lang="ts">
import { computed } from 'vue'

import CodeSnippet from '@/components/CodeSnippet.vue'

const props = defineProps<{
  /** The address of this Quartermaster server. */
  origin: string
}>()

const url = computed(() => `${props.origin}/dav`)
const systems = computed(() => [
  {
    name: 'macOS',
    text: 'In Finder, choose Go > Connect to Server and enter:',
    code: url.value,
  },
  {
    name: 'Windows',
    text: 'In Explorer, choose Map network drive and enter:',
    code: url.value,
  },
  {
    name: 'Linux (GNOME)',
    text: 'In Files, choose Other Locations and enter:',
    code: url.value.replace(/^http/, 'dav'),
  },
  {
    name: 'Any system, with rclone',
    text: 'Put your token into the first command:',
    code:
      `rclone config create kits webdav vendor=other url=${url.value} ` +
      'user=me pass=<app-token>\n' +
      'rclone mount kits: /mnt/kits --vfs-cache-mode writes',
  },
])
</script>

<template>
  <h1>Mount kits as a drive</h1>
  <p>
    Edit kits with your own tools. Agents get your changes at once. Sign in with
    any user name and an
    <router-link
      class="text-primary"
      :to="{ name: 'connect', params: { topic: 'tokens' } }"
      >app token</router-link
    >
    as the password.
  </p>
  <section v-for="system in systems" :key="system.name" class="mt-5">
    <h2>{{ system.name }}</h2>
    <p>{{ system.text }}</p>
    <CodeSnippet :code="system.code" />
  </section>
</template>
