<script setup lang="ts">
// One line under the description of a kit: where it comes from, who gets it,
// and where it can be changed.
import type { RouteLocationRaw } from 'vue-router'

import { repositoryName } from '@/format'

defineProps<{
  /** The sentences about the kit. */
  text: string
  /** The page where its team's lists are changed, if the user may. */
  link: { to: RouteLocationRaw; text: string } | null
  /** Set when the kit is managed in git; the url is null if unknown. */
  git: { url: string | null } | null
}>()
</script>

<template>
  <p class="provenance">
    {{ text }}
    <router-link v-if="link" :to="link.to" class="text-primary">
      {{ link.text }}
    </router-link>
    <template v-if="git"
      >Managed in git{{
        git.url ? ': change it in ' : ', so it cannot be changed here.'
      }}<template v-if="git.url"
        ><a
          :href="git.url"
          target="_blank"
          rel="noopener"
          class="text-primary"
          >{{ repositoryName(git.url) }}</a
        >.</template
      ></template
    >
  </p>
</template>

<style scoped>
.provenance {
  max-width: 80ch;
}
</style>
