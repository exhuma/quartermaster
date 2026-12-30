<script setup lang="ts">
// The kits that spaces offer to each other: anybody can read them here before
// a space subscribes.
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import CatalogList, { type CatalogEntry } from '@/components/CatalogList.vue'
import KitPane from '@/components/kits/KitPane.vue'
import SubscribeDialog from '@/components/spaces/SubscribeDialog.vue'
import SplitView from '@/components/SplitView.vue'
import { useKits } from '@/composables/useKits'
import { getOffers, offerRoute } from '@/composables/useOffers'
import { useRows } from '@/composables/useRows'
import { spaceName, useSpaces } from '@/composables/useSpaces'

const route = useRoute()
const { rows: offers, loaded, error } = useRows(getOffers)
const { kits, fetchKits } = useKits()
const { spaces, fetchSpaces } = useSpaces()

const search = ref<string | null>('')
const subscribing = ref(false)
const message = ref('')

const space = computed(() => String(route.params.space ?? ''))
const name = computed(() => String(route.params.name ?? ''))
const version = computed(() => String(route.params.version ?? ''))

const term = computed(() => (search.value ?? '').trim().toLowerCase())
const entries = computed<CatalogEntry[]>(() =>
  offers.value
    .flatMap((offer) =>
      offer.kits.map((kit) => ({
        ...kit,
        space: offer.space,
        spaceName: offer.space_name,
        to: offerRoute({ name: kit.name, space: offer.space }),
      }))
    )
    .filter((kit) =>
      `${kit.space}/${kit.name} ${kit.spaceName} ${kit.description}`
        .toLowerCase()
        .includes(term.value)
    )
)

const offeredBy = computed(
  () =>
    offers.value.find((offer) => offer.space === space.value)?.space_name ??
    space.value
)
/** Whether the agents of the user get the open kit already. */
const own = computed(() =>
  kits.value.some((kit) => kit.name === name.value && kit.space === space.value)
)
const maySubscribe = computed(() =>
  spaces.value.some(
    ({ slug, permissions }) =>
      permissions.includes('manage') && slug !== space.value
  )
)

// It is about the kit that was open.
watch([space, name], () => (message.value = ''))

async function saved(subscriber: string): Promise<void> {
  subscribing.value = false
  message.value = `Saved. Everybody who gets the kits of ${spaceName(subscriber)} gets the chosen ones from now on.`
  await fetchKits()
}

onMounted(() => Promise.all([fetchKits(), fetchSpaces()]))
</script>

<template>
  <SplitView
    :open="!!name || (loaded && !offers.length)"
    :back="{ name: 'offers' }"
  >
    <template #list>
      <CatalogList
        :search="search ?? ''"
        :entries="entries"
        :searching="!!term"
        noun="offers"
        :current="name ? { name, space } : null"
        @update:search="search = $event"
      />
    </template>

    <v-alert v-if="error" type="error" class="mb-4" :text="error" />
    <v-alert
      v-if="message"
      type="success"
      class="mb-4"
      role="status"
      :text="message"
    />
    <KitPane
      v-if="name"
      :key="`${space}/${name}/${version}`"
      :space="space"
      :name="name"
      :version="version"
      offered
    >
      <template #origin="{ detail }">
        <p>
          Offered by {{ offeredBy }}.
          {{
            detail.mandatory
              ? 'Mandatory for everybody who gets it.'
              : 'Not mandatory.'
          }}
          {{
            own
              ? 'Your agents get it already.'
              : 'Your agents get it only when one of your spaces subscribes to it.'
          }}
        </p>
        <v-btn
          v-if="maySubscribe"
          color="primary"
          variant="outlined"
          class="mt-2"
          @click="subscribing = true"
        >
          Subscribe
        </v-btn>
      </template>
    </KitPane>
    <div v-else class="intro">
      <h1>Kits that spaces offer</h1>
      <p>
        {{
          loaded && !offers.length
            ? 'No space offers a kit yet. A space offers kits with a line in the catalog.toml of its source.'
            : 'Select a kit to read it. Agents get it only when one of their spaces subscribes to it.'
        }}
      </p>
      <v-btn
        v-if="offers.length && maySubscribe"
        color="primary"
        variant="outlined"
        @click="subscribing = true"
      >
        Subscribe to a space
      </v-btn>
    </div>
    <SubscribeDialog
      v-if="subscribing"
      space=""
      :provider="space"
      :kit="name || undefined"
      @saved="saved"
      @close="subscribing = false"
    />
  </SplitView>
</template>

<style scoped>
.intro {
  max-width: 640px;
}

.intro p {
  margin: 12px 0;
}
</style>
