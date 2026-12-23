<script setup lang="ts">
// The name and version of a kit, and what the user can do with it.
import { computed } from 'vue'

import FieldHelp from '@/components/FieldHelp.vue'
import KitMenu from '@/components/kits/KitMenu.vue'
import type { KitDetail } from '@/types/kit'

const props = defineProps<{
  /** The address of the kit: its name, or `team/name`. */
  name: string
  detail: KitDetail
  /** The major version on show. */
  version: string
  isPrivate: boolean
  /** Why the user cannot change the kit; empty when they can. */
  readOnlyReason: string
  /** A section is in the form, so the actions make way. */
  editing: boolean
}>()
defineSlots<{
  /** Actions on the open section. */
  default(): unknown
}>()

/** What holds for the version agents get by default. */
const servedNote = computed(() =>
  props.detail.latest_version === props.detail.versions.at(-1)
    ? 'latest'
    : 'your agents get this'
)
</script>

<template>
  <header class="d-flex align-center flex-wrap ga-3">
    <h1>{{ name }}</h1>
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
          :subtitle="v === detail.latest_version ? servedNote : undefined"
          :to="{ params: { version: v } }"
        />
      </v-list>
    </v-menu>
    <span v-else class="text-medium-emphasis">{{ version }}</span>
    <span v-if="readOnlyReason" class="text-medium-emphasis">
      read-only <FieldHelp :text="readOnlyReason" />
    </span>
    <v-spacer />
    <template v-if="!editing">
      <slot />
      <KitMenu
        :name="name"
        :detail="detail"
        :is-private="isPrivate"
        :can-edit="!readOnlyReason"
      />
    </template>
  </header>
</template>
