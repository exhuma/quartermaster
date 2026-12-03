<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { errorMessage } from '@/api'
import { userManager } from '@/auth/oidc'
import { useAuth } from '@/composables/useAuth'

const router = useRouter()
const { refresh } = useAuth()
const error = ref<string | null>(null)

onMounted(async () => {
  try {
    const user = await userManager.signinRedirectCallback()
    await refresh()
    const returnTo =
      typeof user.state === 'string' && user.state ? user.state : '/'
    await router.replace(returnTo)
  } catch (err) {
    error.value = errorMessage(err)
  }
})
</script>

<template>
  <div class="page">
    <v-alert v-if="error" type="error" title="Sign-in failed" :text="error" />
    <p v-else class="text-medium-emphasis">Signing in…</p>
  </div>
</template>
