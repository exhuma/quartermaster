<script setup lang="ts">
// Asks before something is removed for good. The focus returns to where it was.
import { nextTick, watch } from 'vue'

defineProps<{
  title: string
  text: string
  /** The label of the button that goes ahead. */
  action: string
}>()
const emit = defineEmits<{
  /** The user went ahead. */
  confirm: []
}>()
const open = defineModel<boolean>({ required: true })

let opener: Element | null = null
watch(open, async (isOpen) => {
  if (isOpen) {
    opener = document.activeElement
    return
  }
  await nextTick()
  if (opener instanceof HTMLElement) opener.focus()
})

function confirm(): void {
  emit('confirm')
  open.value = false
}
</script>

<template>
  <v-dialog v-model="open" max-width="440">
    <v-card :title="title" :text="text">
      <v-card-actions>
        <v-spacer />
        <v-btn @click="open = false">Cancel</v-btn>
        <v-btn color="error" variant="flat" @click="confirm">{{
          action
        }}</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
