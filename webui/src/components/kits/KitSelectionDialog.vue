<script setup lang="ts">
// The kit's applicability manifest: what its description cannot say.
import { onMounted, ref } from 'vue'

import { errorMessage } from '@/api'
import { useKit } from '@/composables/useKit'

const props = defineProps<{ name: string }>()
const open = defineModel<boolean>({ required: true })

const tools = ref<string[]>([])
// Keys the server does not use.
const unused = ref<string[]>([])
const error = ref('')

onMounted(async () => {
  try {
    const { requires_tools, ...rest } = await useKit(
      props.name
    ).getApplicability()
    tools.value = requires_tools ?? []
    unused.value = Object.keys(rest).sort()
  } catch (err) {
    error.value = errorMessage(err)
  }
})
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
        <p v-if="tools.length">
          An agent needs these tools for it: {{ tools.join(', ') }}.
        </p>
        <v-alert
          v-if="unused.length"
          type="info"
          :text="`These settings have no effect: ${unused.join(', ')}.`"
        />
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn @click="open = false">Close</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
