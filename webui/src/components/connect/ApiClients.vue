<script setup lang="ts">
import { ref } from 'vue'

import { errorMessage } from '@/api'
import CodeSnippet from '@/components/CodeSnippet.vue'
import { useIntegration } from '@/composables/useIntegration'
import type { IntegrationInfo } from '@/types/kit'

const props = defineProps<{ info: IntegrationInfo }>()

const { registerUserAgent } = useIntegration()
const userAgent = ref('')
const label = ref('')
const result = ref<{ type: 'success' | 'error'; text: string } | null>(null)

const signIn = [
  ['Identity provider', props.info.oidc_issuer],
  ['Client id', props.info.mcp_client_id],
  ['Scopes', props.info.oauth_scopes.join(' ')],
  ['OAuth metadata', props.info.oauth_metadata_url],
].filter(([, value]) => value)

async function register(): Promise<void> {
  try {
    await registerUserAgent(userAgent.value, label.value)
    result.value = {
      type: 'success',
      text: `${userAgent.value} is registered.`,
    }
    userAgent.value = label.value = ''
  } catch (err) {
    result.value = { type: 'error', text: errorMessage(err) }
  }
}
</script>

<template>
  <h1>REST API</h1>
  <p>For your own scripts. Agents and browsers don't need any of this.</p>

  <section class="mt-5">
    <h2>Send this header with every request</h2>
    <CodeSnippet :code="`Accept: ${info.api_media_type}`" />
  </section>

  <section class="mt-5">
    <h2>Register your program</h2>
    <p>Requests from an unknown User-Agent are refused.</p>
    <v-alert
      v-if="result"
      class="mt-2"
      :type="result.type"
      :text="result.text"
    />
    <form class="d-flex align-center ga-3 mt-3" @submit.prevent="register">
      <v-text-field
        v-model="userAgent"
        label="User-Agent"
        placeholder="my-script/1.0"
      />
      <v-text-field v-model="label" label="Label (optional)" />
      <v-btn
        type="submit"
        color="primary"
        variant="flat"
        :disabled="!userAgent"
      >
        Register
      </v-btn>
    </form>
  </section>

  <section class="mt-5">
    <h2>Sign-in details</h2>
    <dl>
      <template v-for="[term, value] in signIn" :key="term">
        <dt class="text-medium-emphasis">{{ term }}</dt>
        <dd class="font-mono">{{ value }}</dd>
      </template>
    </dl>
  </section>
</template>

<style scoped>
dl {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: 4px 20px;
}

dd {
  overflow-wrap: anywhere;
}
</style>
