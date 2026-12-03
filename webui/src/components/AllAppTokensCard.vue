<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { useAllAppTokens } from '@/composables/useAllAppTokens'

const { tokens, fetchTokens, revoke } = useAllAppTokens()

const headers = [
  { title: 'Owner', key: 'user_label' },
  { title: 'User id', key: 'user' },
  { title: 'Label', key: 'label' },
  { title: 'Created', key: 'created' },
  { title: 'Owner last signed in', key: 'last_login' },
  { title: '', key: 'actions', sortable: false, align: 'end' as const },
]

const error = ref<string | null>(null)

async function attempt(action: Promise<void>): Promise<void> {
  error.value = null
  try {
    await action
  } catch (err) {
    error.value = err instanceof Error ? err.message : String(err)
  }
}

onMounted(() => attempt(fetchTokens()))
</script>

<template>
  <v-card class="mt-6" title="App tokens">
    <v-card-text>
      App tokens of all users. Revoking one takes effect at once.
    </v-card-text>
    <v-alert
      v-if="error"
      type="error"
      variant="tonal"
      class="mx-4 mb-4"
      :text="error"
    />
    <v-data-table :headers="headers" :items="tokens" item-value="id">
      <template #item.actions="{ item }">
        <v-btn
          size="small"
          variant="text"
          color="error"
          @click="attempt(revoke(item.id))"
        >
          Revoke
        </v-btn>
      </template>
    </v-data-table>
  </v-card>
</template>
