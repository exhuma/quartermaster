<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import KitFinder from '@/components/kits/KitFinder.vue'
import KitList, { type KitEntry } from '@/components/kits/KitList.vue'
import KitPane from '@/components/kits/KitPane.vue'
import NewKitDialog from '@/components/kits/NewKitDialog.vue'
import SplitView from '@/components/SplitView.vue'
import { findKits, kitRoute, useKits } from '@/composables/useKits'
import { useRemoteSearch } from '@/composables/useRemoteSearch'
import type { KitInfo } from '@/types/kit'

const route = useRoute()
const router = useRouter()
const { kits, loaded, error, fetchKits } = useKits()
/** Shorter texts do not search. */
const MIN_LENGTH = 2
const {
  query,
  results,
  error: searchError,
} = useRemoteSearch(findKits, MIN_LENGTH)

const name = computed(() => String(route.params.name ?? ''))
const version = computed(() => String(route.params.version ?? ''))
const isPrivate = computed(() => route.name === 'private-kit')

const creating = ref(false)
const term = computed(() => (query.value ?? '').trim().toLowerCase())

// The server searches the content of the shared kits. Private kits are not
// part of its index, so they are matched by name and summary here.
const entries = computed<KitEntry[]>(() => {
  if (term.value.length < MIN_LENGTH) {
    return kits.value.map((kit) => ({ kit }))
  }
  const own = kits.value.filter(
    (kit) =>
      kit.private &&
      `${kit.name} ${kit.description}`.toLowerCase().includes(term.value)
  )
  const found = results.value.flatMap((result) => {
    const kit = kits.value.find((k) => !k.private && k.name === result.name)
    const hits = result.sections.map((section) => ({
      title: section.title,
      to: kitRoute({ name: result.name, private: false }, section.id),
    }))
    return kit ? [{ kit, hits }] : []
  })
  return [...own.map((kit) => ({ kit })), ...found]
})

onMounted(fetchKits)

function opened(kit: Pick<KitInfo, 'name' | 'private'>): void {
  void router.push(kitRoute(kit))
}
</script>

<template>
  <SplitView :open="!!name" :back="{ name: 'kits' }">
    <template #list>
      <KitList
        :search="query ?? ''"
        :entries="entries"
        :searching="term.length >= MIN_LENGTH"
        :loaded="loaded"
        :current="name ? { name, private: isPrivate } : null"
        @update:search="query = $event"
        @create="creating = true"
      />
    </template>

    <v-alert
      v-if="error || searchError"
      type="error"
      class="mb-4"
      :text="error ?? searchError"
    />
    <KitPane
      v-if="name"
      :key="`${isPrivate}/${name}/${version}`"
      :name="name"
      :version="version"
      :is-private="isPrivate"
    />
    <KitFinder v-else :kits="kits" />
  </SplitView>

  <NewKitDialog v-model="creating" @created="opened" />
</template>
