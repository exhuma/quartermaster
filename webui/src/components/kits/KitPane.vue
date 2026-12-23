<script setup lang="ts">
// One kit: its sections on the left, the open section on the right.
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { errorMessage } from '@/api'
import KitHeader from '@/components/kits/KitHeader.vue'
import KitOffer from '@/components/kits/KitOffer.vue'
import KitProvenance from '@/components/kits/KitProvenance.vue'
import SectionForm from '@/components/kits/SectionForm.vue'
import MarkdownView from '@/components/MarkdownView.vue'
import { useDiscardGuard } from '@/composables/useDiscardGuard'
import { useKitAccess } from '@/composables/useKitAccess'
import { useKitEditor } from '@/composables/useKitEditor'
import { teamKitRoute, useKits } from '@/composables/useKits'
import { fieldsText } from '@/format'
import type { KitDetail, KitOutline, SectionContent } from '@/types/kit'

const props = defineProps<{
  name: string
  /** The major version to show; the latest when empty. */
  version: string
  isPrivate: boolean
}>()

const route = useRoute()
const router = useRouter()
const { fetchKits } = useKits()
const api = useKitEditor(props.name, props.isPrivate)

const detail = ref<KitDetail | null>(null)
const outline = ref<KitOutline | null>(null)
const section = ref<SectionContent | null>(null)
const error = ref('')
/** What the last change did, for screen readers. */
const message = ref('')
/** The section in the form; null while reading. */
const draft = ref<SectionContent | null>(null)
useDiscardGuard(computed(() => draft.value !== null))

const shownVersion = computed(
  () => props.version || (detail.value?.latest_version ?? '')
)
const sectionId = computed(() =>
  outline.value
    ? String(route.query.section ?? '') || outline.value.sections[0]?.id
    : undefined
)
const { text, link, git, readOnlyReason } = useKitAccess(
  detail,
  props.isPrivate
)

async function attempt(work: () => Promise<void>): Promise<void> {
  error.value = ''
  try {
    await work()
  } catch (err) {
    error.value = errorMessage(err)
  }
}

async function loadOutline(): Promise<void> {
  outline.value = await api.getOutline(shownVersion.value)
}

onMounted(() =>
  attempt(async () => {
    detail.value = await api.getDetail()
    await loadOutline()
  })
)

watch([() => outline.value?.version, sectionId], ([, id]) =>
  attempt(async () => {
    const loaded = id ? await api.getSection(shownVersion.value, id) : null
    if (id === sectionId.value) section.value = loaded
  })
)

/** Another address may lead to the kit now that a team of the user has it. */
async function subscribed(text: string): Promise<void> {
  message.value = text
  await attempt(async () => {
    await fetchKits()
    detail.value = await api.getDetail()
    await loadOutline()
    const { offer } = detail.value
    if (!offer) return
    const { params } = teamKitRoute(offer.address, { team: offer.team.id })
    if (params.name !== props.name) await router.replace({ params })
  })
}

function addSection(): void {
  draft.value = { id: '', title: '', gloss: '', always_load: false, body: '' }
}

async function saved(content: SectionContent): Promise<void> {
  draft.value = null
  section.value = content
  await attempt(loadOutline)
  await router.push({ query: { section: content.id } })
}

async function deleted(): Promise<void> {
  draft.value = null
  await attempt(loadOutline)
  await router.push({ query: {} })
}
</script>

<template>
  <v-alert v-if="error" type="error" class="mb-4" :text="error" />

  <template v-if="detail && outline">
    <KitHeader
      :name="name"
      :detail="detail"
      :version="shownVersion"
      :is-private="isPrivate"
      :read-only-reason="readOnlyReason"
      :editing="!!draft"
    >
      <v-btn
        v-if="section && !readOnlyReason"
        variant="outlined"
        @click="draft = section"
      >
        Edit section
      </v-btn>
    </KitHeader>
    <p class="summary text-medium-emphasis">
      <MarkdownView :source="outline.summary" inline />
    </p>
    <p class="fields">{{ fieldsText(outline.domains) }}</p>
    <KitProvenance :text="text" :link="link" :git="git" />
    <KitOffer
      v-if="detail.offer"
      :offer="detail.offer"
      @subscribed="subscribed"
    />
    <p class="d-sr-only" role="status">{{ message }}</p>

    <div class="columns">
      <nav aria-label="Sections">
        <v-list class="pa-0">
          <v-list-item
            v-for="s in outline.sections"
            :key="s.id"
            :to="{ query: { section: s.id } }"
            :active="!draft && s.id === sectionId"
            :title="s.title"
            color="primary"
          />
        </v-list>
        <v-btn
          v-if="!readOnlyReason && !draft"
          color="primary"
          @click="addSection"
        >
          Add section
        </v-btn>
      </nav>

      <SectionForm
        v-if="draft"
        :name="name"
        :version="shownVersion"
        :is-private="isPrivate"
        :section="draft"
        @saved="saved"
        @deleted="deleted"
        @cancel="draft = null"
      />
      <article v-else-if="section">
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

.fields {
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
