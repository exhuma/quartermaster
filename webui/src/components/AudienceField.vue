<script setup lang="ts">
// Who will see a new kit or prompt. Only editors can add to the shared ones.
import { watchEffect } from 'vue'

import { useMe } from '@/composables/useMe'

const isPrivate = defineModel<boolean>({ required: true })
const { isEditor } = useMe()

watchEffect(() => (isPrivate.value = !isEditor.value))
</script>

<template>
  <v-radio-group
    v-model="isPrivate"
    label="Visible to"
    :messages="isEditor ? '' : 'Only editors can share with everyone.'"
    :disabled="!isEditor"
    inline
  >
    <v-radio label="Everyone" :value="false" />
    <v-radio label="Only you" :value="true" />
  </v-radio-group>
</template>
