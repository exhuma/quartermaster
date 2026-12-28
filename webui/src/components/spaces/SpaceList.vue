<script setup lang="ts">
// The spaces the user is in and, for admins, what concerns all spaces.
import type { Space } from '@/types/space'

defineProps<{
  spaces: Space[]
  /** Whether the first load has finished. */
  loaded: boolean
  mayCreate: boolean
  admin: boolean
}>()
const emit = defineEmits<{
  /** The user wants a new space. */
  create: []
}>()
</script>

<template>
  <v-list aria-labelledby="spaces-heading" role="group">
    <v-list-subheader id="spaces-heading">Your spaces</v-list-subheader>
    <v-list-item
      v-for="space in spaces"
      :key="space.slug"
      :to="{ name: 'space', params: { slug: space.slug } }"
      :title="space.name"
      color="primary"
    >
      <template v-if="space.permissions.includes('manage')" #append>
        <span class="ml-3 text-medium-emphasis">you manage it</span>
      </template>
    </v-list-item>
  </v-list>
  <p v-if="loaded && !spaces.length" class="px-4 text-medium-emphasis">
    You are in no space.
  </p>
  <v-btn
    v-if="mayCreate"
    color="primary"
    class="ml-1 mt-1"
    @click="emit('create')"
  >
    New space
  </v-btn>

  <v-list v-if="admin" aria-labelledby="admin-heading" role="group">
    <v-list-subheader id="admin-heading">For admins</v-list-subheader>
    <v-list-item
      :to="{ name: 'shared-runners' }"
      title="Shared runners"
      color="primary"
    />
    <v-list-item
      :to="{ name: 'unmanaged-spaces' }"
      title="Spaces without a manager"
      color="primary"
    />
  </v-list>
</template>
