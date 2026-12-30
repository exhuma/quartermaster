<script setup lang="ts">
// What somebody may do in a space. Neither permission includes the other.
import type { Permission } from '@/types/space'

const permissions = defineModel<Permission[]>({ required: true })

defineProps<{
  /** The kits cannot be given here. */
  withoutKits?: boolean
}>()

const choices: { value: Permission; label: string; text: string }[] = [
  {
    value: 'read',
    label: 'Gets the kits',
    text: 'The kits and prompts of the space reach the agents of this person.',
  },
  {
    value: 'manage',
    label: 'Manages the space',
    text: 'Changes the people, the sources, the runners and the settings.',
  },
]
</script>

<template>
  <fieldset>
    <legend class="d-sr-only">Permissions</legend>
    <v-checkbox
      v-for="{ value, label, text } in choices"
      :key="value"
      v-model="permissions"
      :value="value"
      :disabled="withoutKits && value === 'read'"
    >
      <template #label>
        <span>
          {{ label }}
          <span class="d-block text-medium-emphasis">{{ text }}</span>
        </span>
      </template>
    </v-checkbox>
  </fieldset>
</template>

<style scoped>
fieldset {
  border: 0;
  margin: 0;
  padding: 0;
}
</style>
