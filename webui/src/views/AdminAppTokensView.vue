<script setup lang="ts">
// The app tokens of all users, for admins.
import { onMounted, ref } from 'vue'

import { errorMessage } from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import ShortId from '@/components/ShortId.vue'
import { useAppTokens } from '@/composables/useAppTokens'
import { formatDate } from '@/format'
import type { AppToken } from '@/types/kit'

const { tokens, fetchTokens, revoke } = useAppTokens({ everyone: true })

const revoking = ref<AppToken | null>(null)
const error = ref('')

async function attempt(work: () => Promise<void>): Promise<void> {
  error.value = ''
  try {
    await work()
  } catch (err) {
    error.value = errorMessage(err)
  }
}

onMounted(() => attempt(fetchTokens))
</script>

<template>
  <div class="page">
    <h1>App tokens</h1>
    <p class="mb-4 text-medium-emphasis">
      The app tokens of all users. An agent with a token sees what its owner
      sees.
    </p>
    <v-alert v-if="error" type="error" class="mb-4" :text="error" />
    <v-table v-if="tokens.length">
      <thead>
        <tr>
          <th>Owner</th>
          <th>Token</th>
          <th>Created</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="token in tokens" :key="token.id">
          <td>
            <template v-if="token.owner_name">{{ token.owner_name }}</template>
            <ShortId v-else :id="token.owner_id" />
          </td>
          <td>{{ token.name }}</td>
          <td>{{ formatDate(token.created_at) }}</td>
          <td class="text-right">
            <v-btn color="error" @click="revoking = token">Revoke</v-btn>
          </td>
        </tr>
      </tbody>
    </v-table>
    <p v-else class="text-medium-emphasis">There are no app tokens.</p>

    <ConfirmDialog
      :model-value="!!revoking"
      title="Revoke this token?"
      :text="`Whatever uses “${revoking?.name}” loses access at once.`"
      action="Revoke"
      @update:model-value="revoking = null"
      @confirm="revoking && attempt(() => revoke(revoking!.id))"
    />
  </div>
</template>
