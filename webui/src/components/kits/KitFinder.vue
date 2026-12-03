<script setup lang="ts">
// What the kits page shows while no kit is open: which kits an agent would get
// for a task. The task is part of the address, so going back returns to it.
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api, errorMessage } from '@/api'
import KitHighlights from '@/components/kits/KitHighlights.vue'
import MarkdownView from '@/components/MarkdownView.vue'
import { kitRoute } from '@/composables/useKits'
import { useLoading } from '@/composables/useLoading'
import type { KitInfo, KitSuggestions } from '@/types/kit'

const props = defineProps<{
  /** The kits the user can see, their private ones first. */
  kits: KitInfo[]
}>()

const route = useRoute()
const router = useRouter()
const { withLoading } = useLoading()

const asked = computed(() => String(route.query.task ?? ''))
const task = ref('')
const found = ref<KitSuggestions | null>(null)
const error = ref('')

const groups = computed(() =>
  (
    [
      ['inlined', 'The agent gets this at once'],
      ['listed', 'The agent can open these'],
      ['always', 'Offered for every task'],
    ] as const
  )
    .map(([delivery, title]) => ({
      title,
      kits: found.value?.kits.filter((k) => k.delivery === delivery) ?? [],
    }))
    .filter((group) => group.kits.length)
)

function pageOf(name: string) {
  const isPrivate = props.kits.find((kit) => kit.name === name)?.private
  return kitRoute({ name, private: !!isPrivate })
}

watch(
  asked,
  async (value) => {
    task.value = value
    found.value = null
    error.value = ''
    if (!value) return
    try {
      const result = await withLoading(
        api.get<KitSuggestions>(
          `/api/kit-suggestions?task=${encodeURIComponent(value)}`
        )
      )
      if (value === asked.value) found.value = result
    } catch (err) {
      if (value === asked.value) error.value = errorMessage(err)
    }
  },
  { immediate: true }
)

function find(): void {
  const value = (task.value ?? '').trim()
  void router.push({ query: value ? { task: value } : {} })
}
</script>

<template>
  <div class="finder">
    <h1>Which kits does a task need?</h1>
    <p class="text-medium-emphasis">
      Describe a task and see what your agent would get.
    </p>
    <form class="d-flex align-center ga-3 my-4" @submit.prevent="find">
      <v-text-field
        v-model="task"
        label="Task"
        placeholder="For example: add login to a Vue app"
        persistent-placeholder
        maxlength="2000"
        clearable
        @click:clear="router.push({ query: {} })"
      />
      <v-btn type="submit" color="primary" variant="flat">Find kits</v-btn>
    </form>

    <v-alert v-if="error" type="error" :text="error" />
    <KitHighlights v-else-if="!asked" :page-of="pageOf" />
    <p v-else-if="!found" class="text-medium-emphasis">Searching…</p>
    <template v-else>
      <p v-if="found.confidence === 'low'">
        Probably no kit fits this task. These come closest.
      </p>
      <section v-for="group in groups" :key="group.title" class="mt-5">
        <h2>{{ group.title }}</h2>
        <ul>
          <li v-for="kit in group.kits" :key="kit.name">
            <router-link :to="pageOf(kit.name)" class="text-primary">
              {{ kit.name }}
            </router-link>
            <MarkdownView
              :source="kit.description"
              inline
              class="text-medium-emphasis"
            />
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<style scoped>
.finder {
  max-width: 820px;
}

ul {
  list-style: none;
  margin: 0;
  padding: 0;
}

li {
  display: flex;
  flex-direction: column;
  padding: 6px 0;
  border-bottom: 1px solid rgb(var(--v-border-color));
}
</style>
