<script setup lang="ts">
// The name and version of a kit, and what the user can do with it.
import KitMenu from '@/components/kits/KitMenu.vue'
import type { KitDetail } from '@/types/kit'

defineProps<{
  detail: KitDetail
  /** The major version on show. */
  version: string
  /** Shown as an offer, of which only the text can be read. */
  offered?: boolean
}>()
</script>

<template>
  <header class="d-flex align-center flex-wrap ga-3">
    <h1>{{ detail.name }}</h1>
    <v-menu v-if="detail.versions.length > 1">
      <template #activator="{ props: menu }">
        <v-btn v-bind="menu" append-icon="mdi-chevron-down">
          {{ version }}
        </v-btn>
      </template>
      <v-list>
        <v-list-item
          v-for="v in detail.versions"
          :key="v"
          :title="v"
          :subtitle="v === detail.latest_version ? 'latest' : undefined"
          :to="{ params: { version: v } }"
        />
      </v-list>
    </v-menu>
    <span v-else class="text-medium-emphasis">{{ version }}</span>
    <v-spacer />
    <KitMenu v-if="!offered" :detail="detail" />
  </header>
</template>
