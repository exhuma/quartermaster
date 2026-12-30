<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import CatalogList from '@/components/CatalogList.vue'
import EmptyCatalog from '@/components/EmptyCatalog.vue'
import PromptPane from '@/components/prompts/PromptPane.vue'
import SplitView from '@/components/SplitView.vue'
import { promptRoute, usePrompts } from '@/composables/usePrompts'
import { useSpaces } from '@/composables/useSpaces'

const route = useRoute()
const { prompts, loaded, error, fetchPrompts } = usePrompts()
const { loaded: spacesLoaded, fetchSpaces } = useSpaces()

const space = computed(() => String(route.params.space ?? ''))
const name = computed(() => String(route.params.name ?? ''))
const query = ref('')
const term = computed(() => (query.value ?? '').trim().toLowerCase())

const entries = computed(() =>
  prompts.value
    .filter((p) =>
      `${p.name} ${p.title} ${p.description}`.toLowerCase().includes(term.value)
    )
    .map((p) => ({
      ...p,
      description: p.description || p.title,
      to: promptRoute(p),
    }))
)

const empty = computed(
  () =>
    loaded.value &&
    spacesLoaded.value &&
    !error.value &&
    !prompts.value.length &&
    !name.value
)

onMounted(() => Promise.all([fetchPrompts(), fetchSpaces()]))
</script>

<template>
  <EmptyCatalog v-if="empty" noun="prompts" />
  <SplitView v-else :open="!!name" :back="{ name: 'prompts' }">
    <template #list>
      <CatalogList
        :search="query ?? ''"
        :entries="entries"
        :searching="!!term"
        noun="prompts"
        :current="name ? { name, space } : null"
        @update:search="query = $event"
      />
    </template>

    <v-alert v-if="error" type="error" class="mb-4" :text="error" />
    <PromptPane
      v-if="name"
      :key="`${space}/${name}`"
      :space="space"
      :name="name"
    />
    <p v-else class="text-medium-emphasis">Select a prompt to read it.</p>
  </SplitView>
</template>
