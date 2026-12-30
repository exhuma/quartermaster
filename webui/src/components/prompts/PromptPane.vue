<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { errorMessage } from '@/api'
import CopyButton from '@/components/CopyButton.vue'
import MarkdownView from '@/components/MarkdownView.vue'
import { usePrompts } from '@/composables/usePrompts'
import { spaceName } from '@/composables/useSpaces'
import type { PromptDetail } from '@/types/prompt'

const props = defineProps<{ space: string; name: string }>()

const { fetchPrompt } = usePrompts()

const prompt = ref<PromptDetail | null>(null)
const error = ref('')

onMounted(async () => {
  try {
    prompt.value = await fetchPrompt(props)
  } catch (err) {
    error.value = errorMessage(err)
  }
})
</script>

<template>
  <v-alert v-if="error" type="error" class="mb-4" :text="error" />

  <div v-if="prompt" class="pane">
    <header class="d-flex flex-wrap ga-3 mb-4">
      <div class="title">
        <h1>{{ prompt.title || prompt.name }}</h1>
        <p class="text-medium-emphasis">{{ prompt.description }}</p>
        <p class="mt-2">
          From
          <router-link
            :to="{ name: 'space', params: { slug: space } }"
            class="text-primary"
            >{{ spaceName(space) }}</router-link
          >.
        </p>
      </div>
      <CopyButton :text="prompt.body" />
    </header>

    <MarkdownView :source="prompt.body" />
  </div>
</template>

<style scoped>
.pane {
  max-width: 800px;
}

.title {
  flex: 1 1 320px;
}
</style>
