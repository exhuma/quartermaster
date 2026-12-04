<script setup lang="ts">
// The kit's applicability manifest: what its description cannot say.
import { onMounted, reactive, ref } from 'vue'

import { errorMessage } from '@/api'
import { useKitEditor } from '@/composables/useKitEditor'
import type { Applicability } from '@/types/kit'

const props = defineProps<{ name: string; canEdit: boolean }>()
const open = defineModel<boolean>({ required: true })

const api = useKitEditor(props.name)
const manifest = reactive({
  always_select: false,
  requires_tools: [] as string[],
})
// Keys the server does not use. Saving drops them.
const unused = ref<string[]>([])
const error = ref('')

onMounted(async () => {
  try {
    const { always_select, requires_tools, ...rest } =
      await api.getApplicability()
    manifest.always_select = always_select === true
    manifest.requires_tools = requires_tools ?? []
    unused.value = Object.keys(rest).sort()
  } catch (err) {
    error.value = errorMessage(err)
  }
})

async function save(): Promise<void> {
  const body: Applicability = {}
  if (manifest.always_select) body.always_select = true
  if (manifest.requires_tools.length) {
    body.requires_tools = manifest.requires_tools
  }
  error.value = ''
  try {
    await api.saveApplicability(body)
    open.value = false
  } catch (err) {
    error.value = errorMessage(err)
  }
}
</script>

<template>
  <v-dialog v-model="open" max-width="560">
    <v-card :title="`When agents get ${name}`">
      <v-card-text class="d-flex flex-column ga-4">
        <v-alert v-if="error" type="error" :text="error" />
        <p>
          Agents get this kit when its summary and section titles fit their
          task.
        </p>
        <v-checkbox
          v-model="manifest.always_select"
          label="Also send it when the task does not match"
          :disabled="!canEdit"
        />
        <v-combobox
          v-model="manifest.requires_tools"
          label="Tools an agent needs for it"
          hint="For example mail.send. Press Enter after each one."
          persistent-hint
          multiple
          chips
          :disabled="!canEdit"
        />
        <v-alert
          v-if="unused.length"
          type="info"
          :text="`These settings have no effect and are removed when you save: ${unused.join(', ')}.`"
        />
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn @click="open = false">{{ canEdit ? 'Cancel' : 'Close' }}</v-btn>
        <v-btn v-if="canEdit" color="primary" variant="flat" @click="save">
          Save
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
