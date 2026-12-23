<script setup lang="ts">
// The app tokens of all users, for admins.
import { onMounted, ref } from 'vue'

import { errorMessage } from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import ShortId from '@/components/ShortId.vue'
import { useAllAppTokens } from '@/composables/useAllAppTokens'
import { formatDate } from '@/format'
import type { AppToken } from '@/types/kit'

const { tokens, fetchTokens, revoke } = useAllAppTokens()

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
      The app tokens of all users. Each works with the rights of its owner.
    </p>
    <v-alert v-if="error" type="error" class="mb-4" :text="error" />
    <v-table v-if="tokens.length">
      <thead>
        <tr>
          <th>Owner</th>
          <th>Token</th>
          <th>Created</th>
          <th>Owner last signed in</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="token in tokens" :key="token.id">
          <td>
            <template v-if="token.user_label">{{ token.user_label }}</template>
            <ShortId v-else :id="token.user" />
          </td>
          <td>{{ token.label || 'No label' }}</td>
          <td>{{ formatDate(token.created) }}</td>
          <td>{{ formatDate(token.last_login) }}</td>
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
      :text="`Whatever uses “${revoking?.label || 'this token'}” loses access at once.`"
      action="Revoke"
      @update:model-value="revoking = null"
      @confirm="revoking && attempt(() => revoke(revoking!.id))"
    />
  </div>
</template>
