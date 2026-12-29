<script setup lang="ts">
// When agents get a kit, and what its applicability.json adds to that.
import type { KitDetail } from '@/types/kit'

const props = defineProps<{ detail: KitDetail }>()
const open = defineModel<boolean>({ required: true })

const { requires_tools: tools = [], ...rest } = props.detail.applicability
/** Keys the server does not use. */
const unused = Object.keys(rest).sort()
</script>

<template>
  <v-dialog v-model="open" max-width="560">
    <v-card :title="`When agents get ${detail.name}`">
      <v-card-text class="d-flex flex-column ga-4">
        <p>
          Agents get this kit when its summary and section titles fit their
          task.
        </p>
        <p v-if="detail.mandatory">
          It is mandatory: agents are pointed at it whatever the task is.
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
