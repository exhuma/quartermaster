<script setup lang="ts">
// What can be done with a kit besides reading it.
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { errorMessage } from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import KitHistoryDialog from '@/components/kits/KitHistoryDialog.vue'
import KitSelectionDialog from '@/components/kits/KitSelectionDialog.vue'
import { useKits } from '@/composables/useKits'
import type { KitDetail } from '@/types/kit'

const props = defineProps<{
  /** The address of the kit: its name, or `team/name`. */
  name: string
  detail: KitDetail
  isPrivate: boolean
  canEdit: boolean
}>()

const router = useRouter()
const { deleteKit } = useKits()
const history = ref(false)
const selection = ref(false)
const deleting = ref(false)
const error = ref('')

async function remove(): Promise<void> {
  try {
    await deleteKit(props.name, props.isPrivate)
    await router.push({ name: 'kits' })
  } catch (err) {
    error.value = errorMessage(err)
  }
}
</script>

<template>
  <v-menu v-if="!isPrivate || canEdit">
    <template #activator="{ props: menu }">
      <v-btn v-bind="menu" variant="outlined">More</v-btn>
    </template>
    <v-list>
      <template v-if="!isPrivate">
        <v-list-item title="Versions and changes" @click="history = true" />
        <v-list-item title="When agents get it" @click="selection = true" />
      </template>
      <v-list-item
        v-if="canEdit"
        title="Delete kit"
        base-color="error"
        @click="deleting = true"
      />
    </v-list>
  </v-menu>

  <KitHistoryDialog
    v-if="history"
    v-model="history"
    :name="name"
    :detail="detail"
  />
  <KitSelectionDialog
    v-if="selection"
    v-model="selection"
    :name="name"
    :can-edit="canEdit"
  />
  <ConfirmDialog
    v-model="deleting"
    title="Delete this kit?"
    :text="`${name} and all its versions will be removed. This cannot be undone.`"
    action="Delete"
    @confirm="remove"
  />
  <v-snackbar
    :model-value="!!error"
    color="error"
    :text="error"
    @update:model-value="error = ''"
  />
</template>
