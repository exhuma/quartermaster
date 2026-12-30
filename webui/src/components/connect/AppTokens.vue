<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { errorMessage } from '@/api'
import CodeSnippet from '@/components/CodeSnippet.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { useAppTokens } from '@/composables/useAppTokens'
import type { AppToken, MintedToken } from '@/types/kit'
import { formatDate } from '@/format'

const { tokens, fetchTokens, mint, revoke } = useAppTokens()

const name = ref('')
const created = ref<MintedToken | null>(null)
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

const create = () =>
  attempt(async () => {
    created.value = await mint(name.value.trim())
    name.value = ''
  })

onMounted(() => attempt(fetchTokens))
</script>

<template>
  <h1>App tokens</h1>
  <p>
    For agents that can't sign in by themselves. An agent with a token sees the
    same kits as you and cannot change anything. A token stops working when you
    haven't signed in here for a while, and works again after you do.
  </p>

  <v-alert v-if="error" type="error" class="mt-4" :text="error" />

  <form class="d-flex align-center ga-3 mt-4" @submit.prevent="create">
    <v-text-field v-model="name" label="What is it for?" maxlength="200" />
    <v-btn
      type="submit"
      color="primary"
      variant="flat"
      :disabled="!name.trim()"
    >
      Create token
    </v-btn>
  </form>
  <div v-if="created" class="mt-4" role="status">
    <strong>Copy the new token now. It won't be shown again.</strong>
    <CodeSnippet :code="created.token" />
  </div>

  <v-table v-if="tokens.length" class="mt-4">
    <thead>
      <tr>
        <th>Token</th>
        <th>Created</th>
        <th></th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="token in tokens" :key="token.id">
        <td>{{ token.name }}</td>
        <td>{{ formatDate(token.created_at) }}</td>
        <td class="text-right">
          <v-btn color="error" @click="revoking = token">Revoke</v-btn>
        </td>
      </tr>
    </tbody>
  </v-table>
  <p v-else class="mt-4 text-medium-emphasis">You have no app tokens.</p>

  <ConfirmDialog
    :model-value="!!revoking"
    title="Revoke this token?"
    :text="`Whatever uses “${revoking?.name}” loses access at once.`"
    action="Revoke"
    @update:model-value="revoking = null"
    @confirm="revoking && attempt(() => revoke(revoking!.id))"
  />
</template>
