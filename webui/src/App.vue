<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import AuthScreen from '@/components/AuthScreen.vue'
import MainNav from '@/components/MainNav.vue'
import UserMenu from '@/components/UserMenu.vue'
import { useAuth } from '@/composables/useAuth'
import { useLoading } from '@/composables/useLoading'
import { useMe } from '@/composables/useMe'
import { useTeams } from '@/composables/useTeams'

const {
  authError,
  checked,
  error,
  isAuthenticated,
  restoreSession,
  signIn,
  signOut,
} = useAuth()
const { isLoading } = useLoading()
const { isAdmin } = useMe()
const { teams, fetchTeams } = useTeams()

// The entries depend on both, and must not move once they are on show.
const rightsKnown = ref(false)

// Who can open one catalog only gets there at once.
const teamsEntry = computed(() => {
  const catalogs = [
    ...(isAdmin.value ? [{ name: 'company-catalog' }] : []),
    ...teams.value.map(({ id }) => ({ name: 'team', params: { id } })),
  ]
  return {
    title: 'Teams',
    to: catalogs.length === 1 ? catalogs[0] : { name: 'teams' },
    pages: ['teams', 'team', 'company-catalog'],
  }
})

// Each entry stays marked while any of its pages is open.
const entries = computed(() => [
  {
    title: 'Kits',
    to: { name: 'kits' },
    pages: ['kits', 'kit', 'private-kit', 'offers'],
  },
  ...(teams.value.length || isAdmin.value ? [teamsEntry.value] : []),
  {
    title: 'Spaces',
    to: { name: 'spaces' },
    pages: [
      'spaces',
      'space',
      'shared-runners',
      'unmanaged-spaces',
      'invitation',
    ],
  },
  {
    title: 'Prompts',
    to: { name: 'prompts' },
    pages: ['prompts', 'prompt', 'private-prompt'],
  },
  { title: 'Metrics', to: { name: 'metrics' }, pages: ['metrics'] },
  { title: 'Connect', to: { name: 'connect' }, pages: ['connect'] },
  ...(isAdmin.value
    ? [
        {
          title: 'App tokens',
          to: { name: 'admin-app-tokens' },
          pages: ['admin-app-tokens'],
        },
      ]
    : []),
])

const ERROR_TITLES = {
  forbidden: 'You cannot use Quartermaster',
  unavailable: 'Sign-in is not available',
  unknown: 'Quartermaster does not answer',
}

watch(
  isAuthenticated,
  async (signedIn) => {
    if (!signedIn) return
    await fetchTeams()
    rightsKnown.value = true
  },
  { immediate: true }
)
</script>

<template>
  <v-app>
    <v-app-bar color="surface" height="44" border="b" flat>
      <router-link to="/" class="brand">Quartermaster</router-link>

      <MainNav
        v-if="isAuthenticated && rightsKnown"
        :entries="entries"
        :page="String($route.name)"
      />
      <v-spacer v-else />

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
      <v-btn v-else-if="checked && !error" @click="signIn">Sign in</v-btn>

      <v-progress-linear
        :active="isLoading"
        indeterminate
        color="primary"
        absolute
        location="bottom"
      />
    </v-app-bar>

    <v-main>
      <AuthScreen
        v-if="authError"
        title="Sign-in failed"
        :text="authError"
        problem
      >
        <v-btn color="primary" variant="flat" @click="signOut">
          Sign out and try again
        </v-btn>
      </AuthScreen>
      <router-view v-else-if="!$route.meta.requiresAuth || isAuthenticated" />
      <p v-else-if="!checked" class="page text-medium-emphasis" role="status">
        Checking your session…
      </p>
      <AuthScreen
        v-else-if="error"
        :title="ERROR_TITLES[error.kind]"
        :text="error.text"
        problem
      >
        <v-btn color="primary" variant="flat" @click="restoreSession">
          Check again
        </v-btn>
      </AuthScreen>
      <AuthScreen
        v-else
        title="Sign in to Quartermaster"
        text="The kits, prompts and settings are for signed-in users."
      >
        <v-btn color="primary" variant="flat" @click="signIn">Sign in</v-btn>
      </AuthScreen>
    </v-main>
  </v-app>
</template>

<style scoped>
.brand {
  color: inherit;
  font-weight: 600;
  margin: 0 24px 0 20px;
  text-decoration: none;
}

@media (max-width: 600px) {
  .brand {
    display: none;
  }

  /* Leaves more room for the pages. */
  .v-app-bar :deep(.v-btn) {
    min-width: 0;
    padding-inline: 8px;
  }

  .v-app-bar :deep(.v-btn__append) {
    display: none;
  }
}
</style>
