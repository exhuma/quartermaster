<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import CatalogList, { type CatalogEntry } from '@/components/CatalogList.vue'
import KitPane from '@/components/kits/KitPane.vue'
import NewKitDialog from '@/components/kits/NewKitDialog.vue'
import SplitView from '@/components/SplitView.vue'
import { useKits } from '@/composables/useKits'
import { useKitSearch } from '@/composables/useKitSearch'
import type { KitInfo } from '@/types/kit'

const route = useRoute()
const router = useRouter()
const { kits, loaded, error, fetchKits } = useKits()
const { results, error: searchError, search, clear } = useKitSearch()

const name = computed(() => String(route.params.name ?? ''))
const version = computed(() => String(route.params.version ?? ''))
const isPrivate = computed(() => route.name === 'private-kit')

const creating = ref(false)
const query = ref('')
const term = computed(() => (query.value ?? '').trim().toLowerCase())

let timer: ReturnType<typeof setTimeout> | undefined
watch(term, (value) => {
  clearTimeout(timer)
  if (value.length < 2) {
    clear()
  } else {
    timer = setTimeout(() => void search(value), 300)
  }
})

function kitRoute(kit: Pick<KitInfo, 'name' | 'private'>, section?: string) {
  return {
    name: kit.private ? 'private-kit' : 'kit',
    params: { name: kit.name },
    query: section ? { section } : {},
  }
}

function toEntry(kit: KitInfo): CatalogEntry {
  return {
    name: kit.name,
    private: kit.private,
    to: kitRoute(kit),
    description: kit.description,
    error: kit.broken ? (kit.error ?? 'unknown error') : null,
  }
}

// The server searches the content of the shared kits. Private kits are not
// part of its index, so they are matched by name and summary here.
const entries = computed<CatalogEntry[]>(() => {
  if (term.value.length < 2) {
    return kits.value.map(toEntry)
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
    return kit ? [{ ...toEntry(kit), hits }] : []
  })
  return [...own.map(toEntry), ...found]
})

onMounted(fetchKits)

function opened(kit: Pick<KitInfo, 'name' | 'private'>): void {
  void router.push(kitRoute(kit))
}
</script>

<template>
  <SplitView :open="!!name" :back="{ name: 'kits' }">
    <template #list>
      <CatalogList
        v-model:search="query"
        :entries="entries"
        :loaded="loaded"
        noun="kits"
        @create="creating = true"
      />
    </template>

    <v-alert
      v-if="error || searchError"
      type="error"
      class="mb-4"
      :text="error ?? searchError ?? ''"
    />
    <KitPane
      v-if="name"
      :key="`${isPrivate}/${name}/${version}`"
      :name="name"
      :version="version"
      :is-private="isPrivate"
    />
    <p v-else class="text-medium-emphasis">Select a kit to read it.</p>
  </SplitView>

  <NewKitDialog v-model="creating" @created="opened" />
</template>
