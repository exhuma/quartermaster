<script setup lang="ts">
// Chooses what one space takes from another one. An existing subscription is
// shown to be changed.
import { computed, onMounted, ref, watch } from 'vue'

import { errorMessage } from '@/api'
import FormDialog from '@/components/FormDialog.vue'
import { getOffers } from '@/composables/useOffers'
import { useSpace } from '@/composables/useSpace'
import { useSpaces } from '@/composables/useSpaces'
import type { Offer, Subscription } from '@/types/subscription'

const props = defineProps<{
  /** The space that subscribes; empty to choose one of the user's. */
  space: string
  /** The space that offers the kits; empty to choose one. */
  provider: string
  /** A kit to start with. */
  kit?: string
}>()
const emit = defineEmits<{
  saved: [subscriber: string]
  /** The user left without a change. */
  close: []
}>()

const { spaces } = useSpaces()

const offers = ref<Offer[] | null>(null)
const error = ref('')
const subscriber = ref(props.space)
const provider = ref(props.provider)
/** The subscription that exists already; `undefined` before it is known. */
const present = ref<Subscription | null>()

const everything = ref(true)
const chosen = ref<string[]>([])
/** The version to hold each kit at; empty to follow new ones. */
const held = ref<Record<string, string>>({})

const providers = computed(() =>
  (offers.value ?? [])
    .filter(({ space }) => space !== subscriber.value)
    .map(({ space, space_name }) => ({ value: space, title: space_name }))
)
const subscribers = computed(() =>
  spaces.value
    .filter(
      ({ slug, permissions }) =>
        permissions.includes('manage') && slug !== props.provider
    )
    .map(({ slug, name }) => ({ value: slug, title: name }))
)
const providerName = computed(
  () =>
    offers.value?.find(({ space }) => space === provider.value)?.space_name ??
    provider.value
)

/** Everything on offer, and what the subscription has in vain. */
const kits = computed(() => {
  const offered =
    offers.value?.find(({ space }) => space === provider.value)?.kits ?? []
  const names = new Set(offered.map(({ name }) => name))
  const gone = (present.value?.kits ?? []).filter(
    ({ name }) => !names.has(name)
  )
  return [
    ...offered.map((kit) => ({ ...kit, offered: true })),
    ...gone.map((kit) => ({ ...kit, offered: false })),
  ].sort((a, b) => a.name.localeCompare(b.name))
})
const taken = (name: string) => everything.value || chosen.value.includes(name)
const mandatory = computed(() =>
  kits.value
    .filter((kit) => kit.mandatory && taken(kit.name))
    .map(({ name }) => name)
)

/** Return the choices of versions; one that is gone stays until changed. */
function versionsOf(name: string, versions: string[]) {
  const all = new Set([...versions, held.value[name]].filter(Boolean))
  return [
    { value: '', title: 'Newest version' },
    ...[...all].map((version) => ({
      value: version,
      title: `Hold ${version}${versions.includes(version) ? '' : ' (missing)'}`,
    })),
  ]
}

async function attempt(work: () => Promise<void>): Promise<void> {
  error.value = ''
  try {
    await work()
  } catch (err) {
    error.value = errorMessage(err)
  }
}

onMounted(() => {
  if (!subscriber.value && subscribers.value.length === 1) {
    subscriber.value = subscribers.value[0].value
  }
  void attempt(async () => {
    offers.value = await getOffers()
  })
})

watch(
  [subscriber, provider],
  ([space, from]) =>
    attempt(async () => {
      present.value = undefined
      if (!space || !from) return
      const all = await useSpace(space).getSubscriptions()
      // The user may have chosen another one in the meantime.
      if (space !== subscriber.value || from !== provider.value) return
      const found = all.find((one) => one.provider === from) ?? null
      const names = found && !found.everything ? found.kits : []
      everything.value = found ? found.everything : !props.kit
      chosen.value = [
        ...new Set([
          ...names.map(({ name }) => name),
          ...(props.kit ? [props.kit] : []),
        ]),
      ]
      held.value = Object.fromEntries(
        (found?.kits ?? []).map((kit) => [kit.name, kit.held ?? ''])
      )
      present.value = found
    }),
  { immediate: true }
)

async function submit(): Promise<void> {
  const names = everything.value
    ? Object.keys(held.value).filter((name) => held.value[name])
    : chosen.value
  await useSpace(subscriber.value).subscribe(provider.value, {
    everything: everything.value,
    kits: Object.fromEntries(
      names.map((name) => [name, held.value[name] || null])
    ),
  })
  emit('saved', subscriber.value)
}
</script>

<template>
  <FormDialog
    :title="
      present ? `Change what comes from ${providerName}` : 'Subscribe to kits'
    "
    :action="present ? 'Save' : 'Subscribe'"
    :disabled="
      present === undefined || !offers || (!everything && !chosen.length)
    "
    :submit="submit"
    @close="emit('close')"
  >
    <v-alert v-if="error" type="error" :text="error" />
    <v-select
      v-if="!props.space"
      v-model="subscriber"
      :items="subscribers"
      label="Space that gets the kits"
    />
    <v-select
      v-if="!props.provider"
      v-model="provider"
      :items="providers"
      label="Space that offers kits"
      no-data-text="No other space offers kits"
    />
    <template v-if="present !== undefined && offers">
      <v-radio-group v-model="everything" label="What to take">
        <v-radio
          :value="true"
          :label="`Everything ${providerName} offers, now and later`"
        />
        <v-radio :value="false" label="Only these kits" />
      </v-radio-group>
      <ul>
        <li v-for="kit in kits" :key="kit.name">
          <v-checkbox
            v-if="!everything"
            v-model="chosen"
            :value="kit.name"
            :label="kit.name"
          />
          <span v-else class="name">{{ kit.name }}</span>
          <v-select
            v-if="taken(kit.name)"
            class="version"
            :model-value="held[kit.name] ?? ''"
            :items="versionsOf(kit.name, kit.versions)"
            :aria-label="`Version of ${kit.name}`"
            @update:model-value="held[kit.name] = $event"
          />
          <p v-if="!kit.offered" class="note text-error">
            Not offered any more
          </p>
          <p v-else-if="kit.error" class="note text-error">
            Cannot be loaded: {{ kit.error }}
          </p>
          <p v-else class="note text-medium-emphasis">
            <strong v-if="kit.mandatory">Mandatory.</strong>
            {{ kit.description }}
          </p>
        </li>
      </ul>
      <p v-if="mandatory.length">
        <strong>Mandatory: {{ mandatory.join(', ') }}.</strong>
        Agents get their descriptions for every task.
      </p>
      <p>
        The kits reach the agents of everybody who gets the kits of the space.
        The managers of {{ providerName }} decide what they say, and can change
        them at any time.
      </p>
    </template>
  </FormDialog>
</template>

<style scoped>
ul {
  list-style: none;
  margin: 0;
  padding: 0;
}

li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 180px;
  align-items: center;
  column-gap: 12px;
  min-height: 48px;
  padding: 4px 0;
  border-bottom: 1px solid rgb(var(--v-border-color));
}

.name {
  overflow-wrap: anywhere;
}

.version {
  grid-column: 2;
}

.note {
  grid-column: 1 / -1;
}
</style>
