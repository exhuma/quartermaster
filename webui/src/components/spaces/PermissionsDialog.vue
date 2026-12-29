<script setup lang="ts">
// Changes what a member or a linked role may do in a space.
import { ref } from 'vue'

import FormDialog from '@/components/FormDialog.vue'
import PermissionPicker from '@/components/spaces/PermissionPicker.vue'
import type { Permission } from '@/types/space'

const props = defineProps<{
  title: string
  /** The present permissions. */
  permissions: Permission[]
  /** Whether the kits cannot be given here. */
  withoutKits?: boolean
  /** Said below the choices. */
  note?: string
  save: (permissions: Permission[]) => Promise<void>
}>()
const emit = defineEmits<{ close: [] }>()

const chosen = ref([...props.permissions])
</script>

<template>
  <FormDialog
    :title="title"
    action="Save"
    :disabled="!chosen.length"
    :submit="() => save(chosen)"
    @close="emit('close')"
  >
    <PermissionPicker v-model="chosen" :without-kits="withoutKits" />
    <p v-if="note">{{ note }}</p>
  </FormDialog>
</template>
