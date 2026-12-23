<script setup lang="ts">
import { computed, onMounted, watch } from 'vue'

import { authError, retryAuthentication } from '@/auth/reauthGuard'
import UserMenu from '@/components/UserMenu.vue'
import { useAuth } from '@/composables/useAuth'
import { useLoading } from '@/composables/useLoading'
import { useMe } from '@/composables/useMe'
import { authDisabled } from '@/config'

const { isAuthenticated, refresh, login, logout } = useAuth()
const { isLoading } = useLoading()
const { isAdmin, fetchMe } = useMe()

// Each entry stays marked while any of its pages is open.
const entries = computed(() => [
  { title: 'Kits', to: 'kits', pages: ['kits', 'kit', 'private-kit'] },
  {
    title: 'Prompts',
    to: 'prompts',
    pages: ['prompts', 'prompt', 'private-prompt'],
  },
  { title: 'Metrics', to: 'metrics', pages: ['metrics'] },
  { title: 'Connect', to: 'connect', pages: ['connect'] },
  ...(isAdmin.value
    ? [
        {
          title: 'App tokens',
          to: 'admin-app-tokens',
          pages: ['admin-app-tokens'],
        },
      ]
    : []),
])

onMounted(refresh)

watch(isAuthenticated, (signedIn) => signedIn && fetchMe(), { immediate: true })
</script>

<template>
  <v-app>
    <v-app-bar color="surface" height="44" border="b" flat>
      <router-link to="/" class="brand">Quartermaster</router-link>

      <nav v-if="isAuthenticated" class="app-nav" aria-label="Main">
        <router-link
          v-for="entry in entries"
          :key="entry.to"
          :to="{ name: entry.to }"
          :class="{ current: entry.pages.includes(String($route.name)) }"
        >
          {{ entry.title }}
        </router-link>
      </nav>

      <v-spacer />

      <v-menu>
        <template #activator="{ props }">
          <v-btn v-bind="props" append-icon="mdi-chevron-down">Help</v-btn>
        </template>
        <v-list>
          <!-- Served by the backend, so not a router link. -->
          <v-list-item
            title="Documentation"
            href="/docs/"
            target="_blank"
            rel="noopener"
          />
          <v-list-item title="Changelog" :to="{ name: 'changelog' }" />
        </v-list>
      </v-menu>
      <UserMenu v-if="isAuthenticated" />
      <v-btn v-else @click="login('/')">Sign in</v-btn>

      <v-progress-linear
        :active="isLoading"
        indeterminate
        color="primary"
        absolute
        location="bottom"
      />
    </v-app-bar>

    <v-main>
      <router-view />
    </v-main>

    <!-- A fresh token is still rejected: say so instead of redirecting again. -->
    <v-dialog
      :model-value="!authDisabled && authError !== null"
      persistent
      max-width="480"
    >
      <v-card title="Sign-in failed">
        <v-card-text>{{ authError }}</v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn @click="logout()">Sign out</v-btn>
          <v-btn color="primary" variant="flat" @click="retryAuthentication()">
            Sign in again
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </v-app>
</template>

<style scoped>
.brand,
.app-nav a {
  color: inherit;
  text-decoration: none;
}

.brand {
  font-weight: 600;
  margin: 0 24px 0 20px;
}

.app-nav {
  display: flex;
  gap: 20px;
  overflow-x: auto;
}

.app-nav a {
  line-height: 44px;
  opacity: var(--v-medium-emphasis-opacity);
}

.app-nav a:hover,
.app-nav a.current {
  opacity: 1;
}

.app-nav a.current {
  font-weight: 600;
  box-shadow: inset 0 -2px rgb(var(--v-theme-primary));
}

@media (max-width: 600px) {
  .brand {
    display: none;
  }

  .app-nav {
    padding-left: 12px;
    gap: 14px;
  }

  /* Leaves room for all pages. */
  .v-app-bar :deep(.v-btn) {
    min-width: 0;
    padding-inline: 8px;
  }

  .v-app-bar :deep(.v-btn__append) {
    display: none;
  }
}
</style>
