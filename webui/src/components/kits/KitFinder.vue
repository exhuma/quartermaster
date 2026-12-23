<script setup lang="ts">
// What the kits page shows while no kit is open: which kits an agent would get
// for a task. The task is part of the address, so going back returns to it.
// The context is not: it may be private.
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { errorMessage } from '@/api'
import KitHighlights from '@/components/kits/KitHighlights.vue'
import KitSuggestion from '@/components/kits/KitSuggestion.vue'
import OfferRow from '@/components/offers/OfferRow.vue'
import { useKitFinder } from '@/composables/useKitFinder'
import { kitRoute, useKits } from '@/composables/useKits'
import { inWords } from '@/format'
import type {
  KitInfo,
  KitSuggestion as SuggestedKit,
  KitSuggestions,
} from '@/types/kit'

const props = defineProps<{
  /** The kits the user can see, their private ones first. */
  kits: KitInfo[]
}>()

const route = useRoute()
const router = useRouter()
const { context, suggest } = useKitFinder()
const { fetchKits } = useKits()

const asked = computed(() => String(route.query.task ?? ''))
const task = ref('')
const found = ref<KitSuggestions | null>(null)
const error = ref('')
/** The context the answer was made for. */
const answeredFor = ref('')

const groups = computed(() =>
  (
    [
      ['inlined', 'The agent gets this at once'],
      ['listed', 'The agent can open these'],
      ['mandatory', 'Mandatory'],
    ] as const
  )
    .map(([delivery, title]) => ({
      title,
      kits: found.value?.kits.filter((k) => k.delivery === delivery) ?? [],
    }))
    .filter((group) => group.kits.length)
)

/** What the context did to the answer, in one sentence; empty if nothing. */
const aboutContext = computed(() => {
  if (!found.value) return ''
  const { state, left_out: left } = found.value.context
  if (!answeredFor.value) {
    return 'Without a context, kits for other kinds of work may show up.'
  }
  if (state === 'skipped') {
    return 'All kits were considered, because the context could not be compared yet.'
  }
  return [unsureAbout(found.value.kits), leftOut(left)]
    .filter(Boolean)
    .join(' ')
})

/** Kits the agent is told to judge itself, because the context is unclear. */
function unsureAbout(kits: SuggestedKit[]): string {
  const unsure = kits.filter((kit) => kit.only_for.length)
  if (!unsure.length) return ''
  const fields = [...new Set(unsure.flatMap((kit) => kit.only_for))]
  return (
    `It is unclear whether the work is about ${fields.map(inWords).join(' or ')}. ` +
    'If it is not, the agent is told to skip ' +
    (unsure.length === 1 ? 'the kit' : `the ${unsure.length} kits`) +
    ' made for that.'
  )
}

function leftOut(left: KitSuggestions['context']['left_out']): string {
  if (!left.length) return ''
  const parts = left.map(
    ({ id, kits, mandatory }) =>
      `${kits} ${kits === 1 ? 'kit' : 'kits'} for ${inWords(id)}` +
      (mandatory ? `, ${mandatory} of them mandatory` : '')
  )
  return `Left out because of the context: ${parts.join('; ')}.`
}

const announcement = computed(() => {
  if (!found.value) return ''
  const { kits, offers } = found.value
  const more = offers.length ? ` ${offers.length} more offered.` : ''
  return kits.length
    ? `${kits.length} ${kits.length === 1 ? 'kit' : 'kits'} found.${more}`
    : `No kit fits this task.${more}`
})

function pageOf(name: string) {
  const isPrivate = props.kits.find((kit) => kit.name === name)?.private
  return kitRoute({ name, private: !!isPrivate })
}

async function load(): Promise<void> {
  const value = asked.value
  const about = context.value ?? ''
  found.value = null
  error.value = ''
  if (!value) return
  try {
    const result = await suggest(value, about)
    if (value !== asked.value) return
    answeredFor.value = about.trim()
    found.value = result
  } catch (err) {
    if (value === asked.value) error.value = errorMessage(err)
  }
}

watch(
  asked,
  (value) => {
    task.value = value
    void load()
  },
  { immediate: true }
)

/** The kit is one the agent gets now, so ask again. */
async function subscribed(): Promise<void> {
  await Promise.all([fetchKits(), load()])
}

function find(): void {
  const value = (task.value ?? '').trim()
  if (value === asked.value) void load()
  else void router.push({ query: value ? { task: value } : {} })
}
</script>

<template>
  <div class="finder">
    <h1>Which kits does a task need?</h1>
    <p class="text-medium-emphasis">
      Describe a task and see what your agent would get.
    </p>
    <form class="d-flex align-start flex-wrap ga-3 my-4" @submit.prevent="find">
      <v-text-field
        v-model="task"
        class="field"
        label="Task"
        placeholder="For example: add login to a Vue app"
        persistent-placeholder
        maxlength="2000"
        clearable
        @click:clear="router.push({ query: {} })"
      />
      <v-text-field
        v-model="context"
        class="field"
        label="What is the work about?"
        hint="One or two sentences: the field and who it is for. For example: Planning events for a design team."
        persistent-hint
        maxlength="2000"
        clearable
      />
      <v-btn type="submit" color="primary" variant="flat">Find kits</v-btn>
    </form>
    <p class="d-sr-only" role="status">{{ announcement }}</p>

    <v-alert v-if="error" type="error" :text="error" />
    <KitHighlights v-else-if="!asked" :page-of="pageOf" />
    <p v-else-if="!found" class="text-medium-emphasis">Searching…</p>
    <template v-else>
      <p v-if="!found.kits.length">
        No kit fits this task. Your agent can carry on without one.
      </p>
      <p v-else-if="found.confidence === 'low'">
        Probably no kit fits this task. These come closest.
      </p>
      <section v-for="group in groups" :key="group.title" class="mt-5">
        <h2>{{ group.title }}</h2>
        <ul>
          <KitSuggestion
            v-for="kit in group.kits"
            :key="kit.name"
            :kit="kit"
            :to="pageOf(kit.name)"
          />
        </ul>
      </section>
      <p v-if="aboutContext" class="mt-5 about-context">{{ aboutContext }}</p>
      <section v-if="found.offers.length" class="mt-7 offers">
        <h2>Offered by other teams, not subscribed</h2>
        <p class="text-medium-emphasis">
          These fit as well, but your agent does not get them.
        </p>
        <ul>
          <OfferRow
            v-for="offer in found.offers"
            :key="offer.address"
            :offer="offer"
            @subscribed="subscribed"
          />
        </ul>
      </section>
    </template>
  </div>
</template>

<style scoped>
.finder {
  max-width: 900px;
}

.field {
  flex: 1 1 14rem;
}

ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
</style>
