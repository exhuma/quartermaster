<script setup lang="ts">
import { ref } from 'vue'

import { errorMessage } from '@/api'
import AudienceField from '@/components/AudienceField.vue'
import { useKits } from '@/composables/useKits'
import { nameRule } from '@/rules'

const emit = defineEmits<{
  /** The kit exists now. */
  created: [kit: { name: string; private: boolean }]
}>()
const open = defineModel<boolean>({ required: true })

const { createKit } = useKits()
const name = ref('')
const summary = ref('')
const isPrivate = ref(true)
const error = ref('')

async function submit(): Promise<void> {
  error.value = ''
  try {
    await createKit(name.value, summary.value, isPrivate.value)
  } catch (err) {
    error.value = errorMessage(err)
    return
  }
  open.value = false
  emit('created', { name: name.value, private: isPrivate.value })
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
        <AudienceField v-model="isPrivate" />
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
