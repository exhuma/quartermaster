<script setup lang="ts">
// A dialog that sends a form. It stays open and says why when that fails.
import { onUnmounted, ref } from 'vue'

import { errorMessage } from '@/api'

const props = defineProps<{
  title: string
  /** The label of the button that sends the form. */
  action: string
  /** Whether something is missing in the form. */
  disabled?: boolean
  /** Sends the form. Who shows the dialog closes it afterwards. */
  submit: () => Promise<void>
}>()
const emit = defineEmits<{
  /** The user left without a change. */
  close: []
}>()

const saving = ref(false)
const error = ref('')

async function send(): Promise<void> {
  if (props.disabled || saving.value) return
  saving.value = true
  error.value = ''
  try {
    await props.submit()
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    saving.value = false
  }
}

const opener = document.activeElement
onUnmounted(() => {
  if (opener instanceof HTMLElement) opener.focus()
})
</script>

<template>
  <v-dialog
    model-value
    max-width="560"
    scrollable
    @update:model-value="emit('close')"
  >
    <v-card tag="form" :title="title" @submit.prevent="send">
      <!-- The padding keeps the label of the first field from being cut. -->
      <v-card-text class="d-flex flex-column ga-4 pt-2">
        <slot />
        <p v-if="error" class="text-error" role="alert">{{ error }}</p>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn @click="emit('close')">Cancel</v-btn>
        <v-btn
          type="submit"
          color="primary"
          variant="flat"
          :disabled="disabled || saving"
        >
          {{ action }}
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
