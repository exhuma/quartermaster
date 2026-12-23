<script setup lang="ts">
// Under an offered kit: whether a team of the user follows an older major
// version, and the button to subscribe or switch.
import { computed } from 'vue'

import SubscribeButton from '@/components/offers/SubscribeButton.vue'
import { inShort } from '@/format'
import type { Offer } from '@/types/offer'

const props = defineProps<{ offer: Offer }>()
const emit = defineEmits<{
  /** A team of the user gets the kit now; `message` says which. */
  subscribed: [message: string]
}>()

const behind = computed(() =>
  props.offer.subscribed_by
    .filter(({ version }) => version !== props.offer.latest_version)
    .map(({ title, version }) => `${title} gets ${version}`)
)
</script>

<template>
  <div class="d-flex align-center flex-wrap gc-3 mt-2">
    <p v-if="behind.length">
      <strong>{{ offer.latest_version }} is available.</strong>
      {{ inShort(behind) }}.
    </p>
    <SubscribeButton
      :offer="offer"
      prominent
      @subscribed="emit('subscribed', $event)"
    />
  </div>
</template>
