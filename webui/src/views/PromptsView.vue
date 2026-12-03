<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import CatalogList from '@/components/CatalogList.vue'
import PromptForm from '@/components/prompts/PromptForm.vue'
import PromptPane from '@/components/prompts/PromptPane.vue'
import SplitView from '@/components/SplitView.vue'
import { usePrompts } from '@/composables/usePrompts'

const route = useRoute()
const router = useRouter()
const { prompts, loaded, error, fetchPrompts } = usePrompts()

const name = computed(() => String(route.params.name ?? ''))
const isPrivate = computed(() => route.name === 'private-prompt')
const creating = ref(false)
const query = ref('')

function promptRoute(prompt: { name: string; private: boolean }) {
  return {
    name: prompt.private ? 'private-prompt' : 'prompt',
    params: { name: prompt.name },
  }
}

const entries = computed(() => {
  const term = (query.value ?? '').trim().toLowerCase()
  return prompts.value
    .filter((p) =>
      `${p.name} ${p.title} ${p.description}`.toLowerCase().includes(term)
    )
    .map((p) => ({
      name: p.name,
      private: p.private,
      to: promptRoute(p),
      description: p.description || p.title,
      error: p.broken ? (p.error ?? 'unknown error') : null,
    }))
})

onMounted(fetchPrompts)

function created(prompt: { name: string; private: boolean }): void {
  creating.value = false
  void router.push(promptRoute(prompt))
}
</script>

<template>
  <SplitView :open="!!name" :back="{ name: 'prompts' }">
    <template #list>
      <CatalogList
        v-model:search="query"
        :entries="entries"
        :loaded="loaded"
        noun="prompts"
        @create="creating = true"
      />
    </template>

    <v-alert v-if="error" type="error" class="mb-4" :text="error" />
    <PromptPane
      v-if="name"
      :key="`${isPrivate}/${name}`"
      :name="name"
      :is-private="isPrivate"
    />
    <p v-else class="text-medium-emphasis">Select a prompt to read it.</p>
  </SplitView>

  <v-dialog v-model="creating" max-width="720" scrollable>
    <v-card title="New prompt">
      <v-card-text>
        <PromptForm @saved="created" @cancel="creating = false" />
      </v-card-text>
    </v-card>
  </v-dialog>
</template>
