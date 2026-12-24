<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { errorMessage } from '@/api'
import KitPlaceField from '@/components/kits/KitPlaceField.vue'
import { addressOf, useKits } from '@/composables/useKits'
import { useKitPlaces } from '@/composables/useKitPlaces'
import { nameRule } from '@/rules'

const emit = defineEmits<{
  /** The kit exists now, under this address. */
  created: [kit: { name: string; private: boolean }]
}>()
const open = defineModel<boolean>({ required: true })

const { createKit } = useKits()
const { places, load } = useKitPlaces()
const name = ref('')
const summary = ref('')
const chosen = ref('private')
const error = ref('')

// The first place that is not only the user's: someone who can add to their
// team's catalog usually means to.
watch(open, async (value) => {
  if (!value) return
  await load()
  chosen.value = places.value[0].key
})

const place = computed(
  () => places.value.find((p) => p.key === chosen.value) ?? places.value.at(-1)!
)

async function submit(): Promise<void> {
  error.value = ''
  const { scope, team } = place.value
  try {
    await createKit(name.value, summary.value, { scope, team })
  } catch (err) {
    error.value = errorMessage(err)
    return
  }
  open.value = false
  emit('created', {
    name:
      scope === 'private' ? name.value : addressOf(name.value, team ?? null),
    private: scope === 'private',
  })
  name.value = summary.value = ''
}
</script>

<template>
  <v-dialog v-model="open" max-width="520">
    <v-card title="New kit">
      <v-card-text class="d-flex flex-column ga-4">
        <v-alert v-if="error" type="error" :text="error" />
        <v-text-field
          v-model="name"
          label="Name"
          placeholder="module-example"
          :rules="[nameRule]"
          autofocus
        />
        <v-textarea
          v-model="summary"
          label="Summary"
          hint="Agents find the kit by this text: say when it applies."
          persistent-hint
          rows="2"
          auto-grow
        />
        <KitPlaceField v-model="chosen" :places="places" />
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn @click="open = false">Cancel</v-btn>
        <v-btn
          color="primary"
          variant="flat"
          :disabled="nameRule(name) !== true || !summary.trim()"
          @click="submit"
        >
          Create
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
