<script setup lang="ts">
// All kits teams offer to each other.
import { computed, onMounted, ref } from 'vue'

import { errorMessage } from '@/api'
import OfferRow from '@/components/offers/OfferRow.vue'
import { useKits } from '@/composables/useKits'
import { getOffers } from '@/composables/useOffers'
import type { Offer } from '@/types/offer'

const { loaded: kitsLoaded, fetchKits } = useKits()

const offers = ref<Offer[] | null>(null)
const search = ref<string | null>('')
const order = ref<'newest' | 'subscribers'>('newest')
const error = ref('')
const message = ref('')

const shown = computed(() => {
  const term = (search.value ?? '').trim().toLowerCase()
  const found = (offers.value ?? []).filter((offer) =>
    `${offer.address} ${offer.team.title} ${offer.description}`
      .toLowerCase()
      .includes(term)
  )
  // The server sends the latest first.
  return order.value === 'newest'
    ? found
    : found.sort((a, b) => b.subscribers - a.subscribers)
})

async function load(): Promise<void> {
  try {
    offers.value = await getOffers()
  } catch (err) {
    error.value = errorMessage(err)
  }
}

onMounted(() => {
  void load()
  // The links to kits need them.
  if (!kitsLoaded.value) void fetchKits()
})

async function subscribed(text: string): Promise<void> {
  message.value = text
  await Promise.all([load(), fetchKits()])
}
</script>

<template>
  <div class="page">
    <h1>Kits offered by teams</h1>
    <p class="mb-4 text-medium-emphasis">
      Agents get an offered kit only when their team subscribes to it.
    </p>
    <v-alert v-if="error" type="error" class="mb-4" :text="error" />
    <p v-if="offers && !offers.length">
      No team offers a kit yet. Editors can offer one on the page of their team.
    </p>
    <template v-else-if="offers">
      <div class="d-flex flex-wrap ga-3 mb-2">
        <v-text-field
          v-model="search"
          class="search"
          label="Search offers"
          type="search"
          clearable
        />
        <v-select
          v-model="order"
          class="order"
          label="Order"
          :items="[
            { value: 'newest', title: 'Newest first' },
            { value: 'subscribers', title: 'Most teams first' },
          ]"
        />
      </div>
      <p v-if="!shown.length" class="text-medium-emphasis">
        Nothing matches your search.
      </p>
      <ul>
        <OfferRow
          v-for="offer in shown"
          :key="offer.address"
          :offer="offer"
          @subscribed="subscribed"
        />
      </ul>
    </template>
    <p class="d-sr-only" role="status">{{ message }}</p>
  </div>
</template>

<style scoped>
.search {
  flex: 1 1 16rem;
}

.order {
  flex: 0 0 12rem;
}

ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
</style>
