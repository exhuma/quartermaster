<script setup lang="ts">
import { reactive, ref } from 'vue'

import { errorMessage } from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { useKitEditor } from '@/composables/useKitEditor'
import { nameRule } from '@/rules'
import type { SectionContent } from '@/types/kit'

const props = defineProps<{
  name: string
  version: string
  isPrivate: boolean
  /** The section to change; one without an id is new. */
  section: SectionContent
}>()
const emit = defineEmits<{
  saved: [section: SectionContent]
  deleted: []
  cancel: []
}>()

const api = useKitEditor(props.name, props.isPrivate)
const isNew = !props.section.id
const form = reactive({ ...props.section })
const error = ref('')
const deleting = ref(false)

async function attempt(work: () => Promise<void>): Promise<void> {
  error.value = ''
  try {
    await work()
  } catch (err) {
    error.value = errorMessage(err)
  }
}

const save = () =>
  attempt(async () => {
    await api.saveSection(props.version, { ...form })
    emit('saved', { ...form })
  })

const remove = () =>
  attempt(async () => {
    await api.deleteSection(props.version, form.id)
    emit('deleted')
  })
</script>

<template>
  <form class="d-flex flex-column ga-4" @submit.prevent="save">
    <v-alert v-if="error" type="error" :text="error" />
    <v-text-field
      v-if="isNew"
      v-model="form.id"
      label="Id"
      hint="Used in links and by agents. It cannot be changed later."
      persistent-hint
      :rules="[nameRule]"
    />
    <v-text-field v-model="form.title" label="Title" />
    <v-text-field
      v-model="form.gloss"
      label="One-line summary"
      hint="Agents read this to decide whether they need the section."
      persistent-hint
      counter="100"
    />
    <v-checkbox
      v-model="form.always_load"
      label="Always send this section with the kit"
    />
    <v-textarea
      v-model="form.body"
      label="Text (Markdown)"
      class="font-mono"
      rows="16"
      auto-grow
    />
    <div class="d-flex ga-2">
      <v-btn v-if="!isNew" color="error" @click="deleting = true">
        Delete section
      </v-btn>
      <v-spacer />
      <v-btn @click="emit('cancel')">Cancel</v-btn>
      <v-btn
        type="submit"
        color="primary"
        variant="flat"
        :disabled="nameRule(form.id) !== true"
      >
        Save
      </v-btn>
    </div>
    <ConfirmDialog
      v-model="deleting"
      title="Delete this section?"
      :text="`“${section.title}” will be removed from ${name}. This cannot be undone.`"
      action="Delete"
      @confirm="remove"
    />
  </form>
</template>
