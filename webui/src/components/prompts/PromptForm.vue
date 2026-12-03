<script setup lang="ts">
import { reactive, ref } from 'vue'

import { errorMessage } from '@/api'
import AudienceField from '@/components/AudienceField.vue'
import { usePrompts, type PromptContent } from '@/composables/usePrompts'
import { nameRule } from '@/rules'

const props = defineProps<{
  /** The prompt to change; absent for a new one. */
  prompt?: PromptContent & { private: boolean }
}>()
const emit = defineEmits<{
  saved: [prompt: { name: string; private: boolean }]
  cancel: []
}>()

const { createPrompt, updatePrompt } = usePrompts()
const form = reactive<PromptContent>({
  name: props.prompt?.name ?? '',
  title: props.prompt?.title ?? '',
  description: props.prompt?.description ?? '',
  body: props.prompt?.body ?? '',
})
const isPrivate = ref(props.prompt?.private ?? true)
const error = ref('')

async function save(): Promise<void> {
  error.value = ''
  try {
    const write = props.prompt ? updatePrompt : createPrompt
    await write({ ...form }, isPrivate.value)
    emit('saved', { name: form.name, private: isPrivate.value })
  } catch (err) {
    error.value = errorMessage(err)
  }
}
</script>

<template>
  <form class="d-flex flex-column ga-4" @submit.prevent="save">
    <v-alert v-if="error" type="error" :text="error" />
    <v-text-field
      v-if="!prompt"
      v-model="form.name"
      label="Name"
      placeholder="release-notes"
      :rules="[nameRule]"
      autofocus
    />
    <v-text-field v-model="form.title" label="Title" />
    <v-text-field v-model="form.description" label="Description" />
    <v-textarea
      v-model="form.body"
      label="Text (Markdown)"
      class="font-mono"
      rows="12"
      auto-grow
    />
    <AudienceField v-if="!prompt" v-model="isPrivate" />
    <div class="d-flex justify-end ga-2">
      <v-btn @click="emit('cancel')">Cancel</v-btn>
      <v-btn
        type="submit"
        color="primary"
        variant="flat"
        :disabled="nameRule(form.name) !== true || !form.body"
      >
        {{ prompt ? 'Save' : 'Create' }}
      </v-btn>
    </div>
  </form>
</template>
