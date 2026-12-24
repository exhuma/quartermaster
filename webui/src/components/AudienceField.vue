<script setup lang="ts">
// Who will see a new kit or prompt. Only admins can add to the shared ones.
import { watchEffect } from 'vue'

import { useMe } from '@/composables/useMe'

const isPrivate = defineModel<boolean>({ required: true })
const { isAdmin } = useMe()

watchEffect(() => (isPrivate.value = !isAdmin.value))
</script>

<template>
  <v-radio-group
    v-model="isPrivate"
    label="Visible to"
    :messages="isAdmin ? '' : 'Only admins can share with everyone.'"
    :disabled="!isAdmin"
    inline
  >
    <v-radio label="Everyone" :value="false" />
    <v-radio label="Only you" :value="true" />
  </v-radio-group>
</template>
