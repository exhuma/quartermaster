<script setup lang="ts">
// Where a new kit goes. Offers only the places the user may write to.
import type { NamedKitPlace } from '@/composables/useKitPlaces'

defineProps<{
  places: NamedKitPlace[]
}>()
/** The key of the chosen place. */
const chosen = defineModel<string>({ required: true })
</script>

<template>
  <v-radio-group
    v-model="chosen"
    label="Add it to"
    :messages="
      places.length < 2
        ? 'Editors can add kits for their team, admins for everyone.'
        : ''
    "
    :disabled="places.length < 2"
  >
    <v-radio
      v-for="place in places"
      :key="place.key"
      :label="place.label"
      :value="place.key"
    />
  </v-radio-group>
</template>
