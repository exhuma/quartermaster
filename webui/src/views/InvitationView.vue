<script setup lang="ts">
// What an invitation means, and the way to accept it.
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError, errorMessage } from '@/api'
import { useInvitation } from '@/composables/useInvitation'
import { useSpaces } from '@/composables/useSpaces'
import { formatDate } from '@/format'
import type { InvitationPreview } from '@/types/space'

const router = useRouter()
const { token, dropInvitation } = useInvitation()
const { spaces, fetchSpaces, previewInvitation, acceptInvitation } = useSpaces()

const offer = ref<InvitationPreview | null>(null)
const error = ref('')
const declined = ref(false)
const accepting = ref(false)

/** What the user would get that they do not have. */
const gains = computed(() => {
  const held =
    spaces.value.find(({ slug }) => slug === offer.value?.slug)?.permissions ??
    []
  return (offer.value?.permissions ?? []).filter((p) => !held.includes(p))
})

/** Show why it failed. An invitation the server does not know is over. */
function fail(err: unknown): void {
  error.value = errorMessage(err)
  if (err instanceof ApiError && err.status === 404) {
    dropInvitation()
    offer.value = null
    error.value =
      'This invitation does not work any more: it was used, withdrawn or has expired. Ask the person who sent it for a new one.'
  }
}

async function look(value: string): Promise<void> {
  offer.value = null
  error.value = ''
  declined.value = false
  try {
    const [found] = await Promise.all([previewInvitation(value), fetchSpaces()])
    offer.value = found
  } catch (err) {
    fail(err)
  }
}

// Another link can be opened while the page is shown.
watch(token, (value) => value && void look(value), { immediate: true })

async function openSpace(slug: string): Promise<void> {
  dropInvitation()
  await router.push({ name: 'space', params: { slug } })
}

async function accept(): Promise<void> {
  if (!token.value || accepting.value) return
  accepting.value = true
  error.value = ''
  try {
    await openSpace((await acceptInvitation(token.value)).slug)
  } catch (err) {
    fail(err)
  } finally {
    accepting.value = false
  }
}

function decline(): void {
  dropInvitation()
  offer.value = null
  declined.value = true
}
</script>

<template>
  <div class="page">
    <v-alert v-if="error" type="error" class="mb-4" :text="error" />

    <template v-if="offer">
      <h1>Invitation to {{ offer.name }}</h1>
      <p v-if="offer.description" class="description mt-2">
        {{ offer.description }}
      </p>

      <template v-if="gains.length">
        <h2 class="mt-6">If you accept</h2>
        <ul>
          <li v-if="gains.includes('read')">
            <strong
              >The kits and prompts of this space reach your agents.</strong
            >
            They are instructions that your agents follow. The managers of the
            space decide what they say and can change them at any time.
          </li>
          <li v-if="gains.includes('manage')">
            <strong>You manage the space</strong>: its people, its sources and
            its settings.
            <template v-if="!offer.permissions.includes('read')">
              Its kits do not reach your agents.
            </template>
          </li>
          <li>Everybody in the space sees your name.</li>
        </ul>
        <p class="mt-4">You can leave the space at any time.</p>
        <div class="d-flex ga-2 mt-4">
          <v-btn
            color="primary"
            variant="flat"
            :disabled="accepting"
            @click="accept"
          >
            Accept
          </v-btn>
          <v-btn @click="decline">Decline</v-btn>
        </div>
        <p class="mt-4 text-medium-emphasis">
          The invitation works once, until {{ formatDate(offer.expires_at) }}.
        </p>
      </template>
      <template v-else>
        <p class="mt-4">
          You have everything that this invitation offers. It still works for
          somebody else.
        </p>
        <v-btn
          color="primary"
          variant="flat"
          class="mt-4"
          @click="openSpace(offer.slug)"
        >
          Open the space
        </v-btn>
      </template>
    </template>

    <template v-else-if="!token && !error">
      <h1>{{ declined ? 'You have not joined' : 'No invitation' }}</h1>
      <p class="mt-2">
        {{
          declined
            ? 'If you change your mind, open the link again.'
            : 'Open the link that you received once more, or ask for a new one.'
        }}
      </p>
    </template>
  </div>
</template>

<style scoped>
.page {
  max-width: 680px;
}

.description {
  white-space: pre-line;
}

ul {
  margin: 8px 0 0;
  padding-left: 20px;
}

li + li {
  margin-top: 8px;
}
</style>
