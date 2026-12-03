<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { errorMessage } from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import CopyButton from '@/components/CopyButton.vue'
import FieldHelp from '@/components/FieldHelp.vue'
import MarkdownView from '@/components/MarkdownView.vue'
import PromptForm from '@/components/prompts/PromptForm.vue'
import { useDiscardGuard } from '@/composables/useDiscardGuard'
import { useMe } from '@/composables/useMe'
import { usePrompts } from '@/composables/usePrompts'
import type { PromptDetail } from '@/types/prompt'

const props = defineProps<{ name: string; isPrivate: boolean }>()

const router = useRouter()
const { isEditor } = useMe()
const { fetchPrompt, deletePrompt } = usePrompts()

const prompt = ref<PromptDetail | null>(null)
const editing = ref(false)
const deleting = ref(false)
const error = ref('')
useDiscardGuard(editing)

const readOnlyReason = computed(() => {
  if (props.isPrivate || !prompt.value) return ''
  if (!prompt.value.editable) {
    return `This prompt comes from "${prompt.value.source_layer}", which cannot be changed here.`
  }
  return isEditor.value ? '' : 'Only editors can change shared prompts.'
})

async function attempt(work: () => Promise<void>): Promise<void> {
  error.value = ''
  try {
    await work()
  } catch (err) {
    error.value = errorMessage(err)
  }
}

const load = () =>
  attempt(async () => {
    const loaded = await fetchPrompt(props.name, props.isPrivate)
    prompt.value = { ...loaded, private: props.isPrivate }
  })

const remove = () =>
  attempt(async () => {
    await deletePrompt(props.name, props.isPrivate)
    await router.push({ name: 'prompts' })
  })

async function saved(): Promise<void> {
  editing.value = false
  await load()
}

onMounted(load)
</script>

<template>
  <v-alert v-if="error" type="error" class="mb-4" :text="error" />

  <div v-if="prompt" class="pane">
    <header class="d-flex flex-wrap ga-3 mb-4">
      <div class="title">
        <h1>{{ prompt.title || prompt.name }}</h1>
        <p class="text-medium-emphasis">{{ prompt.description }}</p>
      </div>
      <span v-if="readOnlyReason" class="text-medium-emphasis">
        read-only <FieldHelp :text="readOnlyReason" />
      </span>
      <template v-if="!editing">
        <CopyButton :text="prompt.body" />
        <template v-if="!readOnlyReason">
          <v-btn variant="outlined" @click="editing = true">Edit</v-btn>
          <v-btn color="error" @click="deleting = true">Delete</v-btn>
        </template>
      </template>
    </header>

    <PromptForm
      v-if="editing"
      :prompt="prompt"
      @saved="saved"
      @cancel="editing = false"
    />
    <MarkdownView v-else :source="prompt.body" />
  </div>

  <ConfirmDialog
    v-model="deleting"
    title="Delete this prompt?"
    :text="`${name} will be removed. This cannot be undone.`"
    action="Delete"
    @confirm="remove"
  />
</template>

<style scoped>
.pane {
  max-width: 800px;
}

.title {
  flex: 1 1 320px;
}
</style>
