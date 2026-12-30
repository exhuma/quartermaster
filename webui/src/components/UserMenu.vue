<script setup lang="ts">
// Who is signed in, the colour scheme, the running build, and signing out.
import BuildMeta from '@/components/BuildMeta.vue'
import ShortId from '@/components/ShortId.vue'
import { useAuth } from '@/composables/useAuth'
import { useThemeMode, type ThemeMode } from '@/composables/useThemeMode'

const { displayName, fixedUser, userId, signOut } = useAuth()
const { mode, setMode } = useThemeMode()

const schemes: { value: ThemeMode; title: string }[] = [
  { value: 'system', title: 'System colours' },
  { value: 'light', title: 'Light' },
  { value: 'dark', title: 'Dark' },
]
</script>

<template>
  <v-menu>
    <template #activator="{ props }">
      <v-btn
        v-bind="props"
        append-icon="mdi-chevron-down"
        class="mr-2"
        :aria-label="displayName || 'Account'"
      >
        <v-icon class="d-sm-none" icon="mdi-account" />
        <span class="d-none d-sm-inline">{{ displayName || 'Account' }}</span>
      </v-btn>
    </template>
    <v-list min-width="200">
      <v-list-item
        v-for="scheme in schemes"
        :key="scheme.value"
        :title="scheme.title"
        :append-icon="mode === scheme.value ? 'mdi-check' : undefined"
        @click="setMode(scheme.value)"
      />
      <v-divider class="my-1" />
      <v-list-item v-if="!fixedUser" title="Sign out" @click="signOut" />
      <!-- An admin needs it to appoint somebody as the manager of a space. -->
      <p v-if="userId" class="px-4 pt-2 text-medium-emphasis">
        Your user id: <ShortId :id="userId" />
      </p>
      <BuildMeta class="px-4 py-2" />
    </v-list>
  </v-menu>
</template>
