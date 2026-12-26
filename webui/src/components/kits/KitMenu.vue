<script setup lang="ts">
// More about a shared kit than its text.
import { ref } from 'vue'

import KitHistoryDialog from '@/components/kits/KitHistoryDialog.vue'
import KitSelectionDialog from '@/components/kits/KitSelectionDialog.vue'
import type { KitDetail } from '@/types/kit'

defineProps<{
  /** The address of the kit: its name, or `team/name`. */
  name: string
  detail: KitDetail
}>()

const history = ref(false)
const selection = ref(false)
</script>

<template>
  <v-menu>
    <template #activator="{ props: menu }">
      <v-btn v-bind="menu" variant="outlined">More</v-btn>
    </template>
    <v-list>
      <v-list-item title="Versions and changes" @click="history = true" />
      <v-list-item title="When agents get it" @click="selection = true" />
    </v-list>
  </v-menu>

  <KitHistoryDialog
    v-if="history"
    v-model="history"
    :name="name"
    :detail="detail"
  />
  <KitSelectionDialog v-if="selection" v-model="selection" :name="name" />
</template>
