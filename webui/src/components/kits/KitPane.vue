<script setup lang="ts">
// One kit: its sections on the left, the open section on the right.
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { errorMessage } from '@/api'
import KitHeader from '@/components/kits/KitHeader.vue'
import MarkdownView from '@/components/MarkdownView.vue'
import { useKit } from '@/composables/useKit'
import { spaceName } from '@/composables/useSpaces'
import { fieldsText, inShort } from '@/format'
import type { KitDetail, KitOutline, SectionContent } from '@/types/kit'

const props = defineProps<{
  space: string
  name: string
  /** The major version to show; the latest when empty. */
  version: string
  /** Show it as its space offers it, to somebody who may not get it. */
  offered?: boolean
}>()
defineSlots<{
  /** Where the kit comes from, instead of the text for one's own kits. */
  origin?(props: { detail: KitDetail }): unknown
}>()

const route = useRoute()
const api = useKit(props, props.offered)

const detail = ref<KitDetail | null>(null)
const outline = ref<KitOutline | null>(null)
const section = ref<SectionContent | null>(null)
const error = ref('')

const shownVersion = computed(
  () => props.version || (detail.value?.latest_version ?? '')
)
const subscribers = computed(() =>
  (detail.value?.subscriptions ?? []).map(({ space, held }) =>
    held ? `${spaceName(space)} (held at ${held})` : spaceName(space)
  )
)
const sectionId = computed(() =>
  outline.value
    ? String(route.query.section ?? '') || outline.value.sections[0]?.id
    : undefined
)

async function attempt(work: () => Promise<void>): Promise<void> {
  error.value = ''
  try {
    await work()
  } catch (err) {
    error.value = errorMessage(err)
  }
}

onMounted(() =>
  attempt(async () => {
    detail.value = await api.getDetail()
    outline.value = await api.getOutline(shownVersion.value)
  })
)

watch([() => outline.value?.version, sectionId], ([, id]) =>
  attempt(async () => {
    const loaded = id ? await api.getSection(shownVersion.value, id) : null
    if (id === sectionId.value) section.value = loaded
  })
)
</script>

<template>
  <v-alert v-if="error" type="error" class="mb-4" :text="error" />

  <template v-if="detail && outline">
    <KitHeader :detail="detail" :version="shownVersion" :offered="offered" />
    <p class="summary text-medium-emphasis">
      <MarkdownView :source="outline.summary" inline />
    </p>
    <p class="fields">{{ fieldsText(outline.domains) }}</p>
    <slot name="origin" :detail="detail">
      <p class="origin">
        <template v-if="subscribers.length">
          From the space <code>{{ space }}</code
          >, by a subscription of {{ inShort(subscribers) }}.
        </template>
        <template v-else>
          From
          <router-link
            :to="{ name: 'space', params: { slug: space } }"
            class="text-primary"
            >{{ spaceName(space) }}</router-link
          >.
        </template>
        {{
          detail.mandatory
            ? `Mandatory for everybody who gets ${subscribers.length ? 'it' : 'the kits of this space'}.`
            : 'Not mandatory.'
        }}
        <template v-if="detail.address !== detail.name">
          Another space has a kit of this name, so agents call this one
          <code>{{ detail.address }}</code
          >.
        </template>
      </p>
    </slot>

    <div class="columns">
      <nav aria-label="Sections">
        <v-list class="pa-0">
          <v-list-item
            v-for="s in outline.sections"
            :key="s.id"
            :to="{ query: { section: s.id } }"
            :active="s.id === sectionId"
            :title="s.title"
            color="primary"
          />
        </v-list>
      </nav>

      <article v-if="section">
        <p v-if="section.always_load" class="text-medium-emphasis">
          Agents always get this section with the kit.
        </p>
        <MarkdownView :source="section.body" />
      </article>
    </div>
  </template>
</template>

<style scoped>
.summary {
  max-width: 80ch;
  margin: 4px 0 4px;
}

.fields,
.origin {
  max-width: 80ch;
}

.columns {
  margin-top: 16px;
}

.columns {
  display: grid;
  grid-template-columns: minmax(160px, 220px) minmax(0, 760px);
  gap: 28px;
  align-items: start;
}

@media (max-width: 1100px) {
  .columns {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
