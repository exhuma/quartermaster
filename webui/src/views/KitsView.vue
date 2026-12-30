<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'

import CatalogList, { type CatalogEntry } from '@/components/CatalogList.vue'
import EmptyCatalog from '@/components/EmptyCatalog.vue'
import KitFinder from '@/components/kits/KitFinder.vue'
import KitPane from '@/components/kits/KitPane.vue'
import SplitView from '@/components/SplitView.vue'
import { findKits, kitRoute, useKits } from '@/composables/useKits'
import { useRemoteSearch } from '@/composables/useRemoteSearch'
import { useSpaces } from '@/composables/useSpaces'

const route = useRoute()
const { kits, loaded, error, fetchKits } = useKits()
const { loaded: spacesLoaded, fetchSpaces } = useSpaces()
/** Shorter texts do not search. */
const MIN_LENGTH = 2
const {
  query,
  results,
  error: searchError,
} = useRemoteSearch(findKits, MIN_LENGTH)

const space = computed(() => String(route.params.space ?? ''))
const name = computed(() => String(route.params.name ?? ''))
const version = computed(() => String(route.params.version ?? ''))

const term = computed(() => (query.value ?? '').trim().toLowerCase())

const entries = computed<CatalogEntry[]>(() => {
  const all = kits.value.map((kit) => ({ ...kit, to: kitRoute(kit) }))
  if (term.value.length < MIN_LENGTH) return all
  return results.value.flatMap(({ name: address, sections }) => {
    const kit = all.find((entry) => entry.address === address)
    if (!kit) return []
    const hits = sections.map(({ id, title }) => ({
      title,
      to: kitRoute(kit, id),
    }))
    return [{ ...kit, hits }]
  })
})

const empty = computed(
  () =>
    loaded.value &&
    spacesLoaded.value &&
    !error.value &&
    !kits.value.length &&
    !name.value
)

onMounted(() => Promise.all([fetchKits(), fetchSpaces()]))
</script>

<template>
  <EmptyCatalog v-if="empty" noun="kits" />
  <SplitView v-else :open="!!name" :back="{ name: 'kits' }">
    <template #list>
      <CatalogList
        :search="query ?? ''"
        :entries="entries"
        :searching="term.length >= MIN_LENGTH"
        noun="kits"
        :current="name ? { name, space } : null"
        @update:search="query = $event"
      />
    </template>

    <v-alert
      v-if="error || searchError"
      type="error"
      class="mb-4"
      :text="error || searchError"
    />
    <KitPane
      v-if="name"
      :key="`${space}/${name}/${version}`"
      :space="space"
      :name="name"
      :version="version"
    />
    <KitFinder v-else />
  </SplitView>
</template>
