<script setup lang="ts">
// Gives an offered kit to a team of the user, or its latest major version to
// one that follows an older one. It shows nothing when there is no such team.
import { computed, ref } from 'vue'

import SubscribeDialog from '@/components/offers/SubscribeDialog.vue'
import { teamsToSubscribe, versionOf } from '@/composables/useOffers'
import { useTeams } from '@/composables/useTeams'
import type { Offer } from '@/types/offer'

const props = defineProps<{
  offer: Offer
  /** It is the main action of its page. */
  prominent?: boolean
}>()
const emit = defineEmits<{
  /** A team gets the kit now; `message` says which. */
  subscribed: [message: string]
}>()

const { teams } = useTeams()
const open = ref(false)
const candidates = computed(() => teamsToSubscribe(props.offer, teams.value))
const isSwitch = computed(() =>
  candidates.value.every((team) => versionOf(props.offer, team.id))
)
const label = computed(() =>
  isSwitch.value ? `Switch to ${props.offer.latest_version}` : 'Subscribe'
)

function subscribed(message: string): void {
  open.value = false
  emit('subscribed', message)
}
</script>

<template>
  <v-btn
    v-if="candidates.length"
    color="primary"
    :variant="prominent ? 'flat' : undefined"
    :aria-label="`${label}: ${offer.address}`"
    @click="open = true"
  >
    {{ label }}
  </v-btn>
  <SubscribeDialog
    v-if="open"
    :offer="offer"
    :teams="candidates"
    @subscribed="subscribed"
    @close="open = false"
  />
</template>
