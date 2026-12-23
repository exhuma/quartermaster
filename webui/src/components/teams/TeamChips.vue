<script setup lang="ts">
// The teams that subscribe to a kit. Many are cut to the first few.
import { computed, ref } from 'vue'

import type { TeamRef } from '@/types/kit'

const SHOWN = 4

const props = defineProps<{ teams: TeamRef[] }>()

const all = ref(false)
// Hiding a single one would save nothing.
const hidden = computed(() =>
  all.value || props.teams.length <= SHOWN + 1 ? 0 : props.teams.length - SHOWN
)
const shown = computed(() =>
  props.teams.slice(0, props.teams.length - hidden.value)
)
</script>

<template>
  <div class="d-flex flex-wrap align-center ga-1">
    <v-chip v-for="team in shown" :key="team.id" size="small">
      {{ team.title }}
    </v-chip>
    <v-btn
      v-if="hidden"
      class="font-weight-regular px-2"
      height="24"
      @click="all = true"
    >
      and {{ hidden }} more
    </v-btn>
  </div>
</template>
