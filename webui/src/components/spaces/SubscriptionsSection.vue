<script setup lang="ts">
// The kits that a space gets from other spaces. Everybody in it sees them, and
// its managers change them.
import { ref } from 'vue'

import ConfirmDialog from '@/components/ConfirmDialog.vue'
import ListRow from '@/components/ListRow.vue'
import ListSection from '@/components/ListSection.vue'
import SubscribeDialog from '@/components/spaces/SubscribeDialog.vue'
import { offerRoute } from '@/composables/useOffers'
import { useRowRemoval } from '@/composables/useRowRemoval'
import { useRows } from '@/composables/useRows'
import { useSpace } from '@/composables/useSpace'
import type { Space } from '@/types/space'
import type { SubscribedKit, Subscription } from '@/types/subscription'

const HEADING = 'space-subscriptions'

const props = defineProps<{ space: Space; manages: boolean }>()

const { getSubscriptions, unsubscribe } = useSpace(props.space.slug)
const { rows, loaded, error, refresh } = useRows(getSubscriptions)
const { asking, failed, remove } = useRowRemoval<Subscription>(HEADING)

/** What the dialog changes: a provider, or `''` for a new one. */
const editing = ref<string | null>(null)

const nameOf = ({ provider, provider_name }: Subscription) =>
  provider_name ?? provider

/** Return why agents do not get a kit, empty when they do. */
function problemOf({ state, held, error: broken }: SubscribedKit): string {
  if (state === 'not_offered') return 'is not offered any more'
  if (state === 'version_missing') return `has no ${held} any more`
  return broken ? `cannot be loaded: ${broken}` : ''
}

/** Return the kits to name: those with something to say, if it takes all. */
function named({ everything, kits }: Subscription): SubscribedKit[] {
  return everything
    ? kits.filter((kit) => kit.held || kit.mandatory || problemOf(kit))
    : kits
}

const available = ({ kits }: Subscription) =>
  kits.filter((kit) => !problemOf(kit)).length

async function saved(): Promise<void> {
  editing.value = null
  await refresh()
}

function end({ provider }: Subscription): Promise<void> {
  return remove(provider, async () => {
    await unsubscribe(provider)
    await refresh()
  })
}
</script>

<template>
  <ListSection
    :heading-id="HEADING"
    title="Subscriptions"
    :count="rows.length"
    note="Kits of other spaces. Everybody who gets the kits of this space gets them too."
  >
    <template #action>
      <v-btn v-if="manages" color="primary" @click="editing = ''">
        Subscribe to a space
      </v-btn>
    </template>

    <ListRow
      v-for="row in rows"
      :key="row.provider"
      :title="nameOf(row)"
      :error="failed.key === row.provider ? failed.text : undefined"
    >
      <p v-if="row.provider_name === null" class="text-error">
        This space offers no kits any more. Agents get nothing from it.
      </p>
      <p v-else-if="row.everything">
        Every kit it offers: {{ available(row) }} now.
      </p>
      <ul v-if="row.provider_name !== null">
        <li v-for="kit in named(row)" :key="kit.name">
          <span v-if="problemOf(kit)" class="text-error">
            {{ kit.name }} {{ problemOf(kit) }}
          </span>
          <template v-else>
            <router-link
              :to="offerRoute({ name: kit.name, space: row.provider })"
              class="text-primary"
              >{{ kit.name }}</router-link
            >
            <template v-if="kit.held"> held at {{ kit.held }}</template>
            <template v-if="kit.mandatory"> mandatory</template>
          </template>
        </li>
      </ul>
      <template v-if="manages" #action>
        <v-btn
          :aria-label="`Change what comes from ${nameOf(row)}`"
          @click="editing = row.provider"
        >
          Change
        </v-btn>
        <v-btn
          class="text-medium-emphasis font-weight-regular"
          :aria-label="`Unsubscribe from ${nameOf(row)}`"
          @click="asking = row"
        >
          Unsubscribe
        </v-btn>
      </template>
    </ListRow>
    <ListRow
      v-if="loaded && !rows.length"
      title="This space subscribes to no other space."
    />
  </ListSection>
  <v-alert v-if="error" type="error" class="mt-2" :text="error" />

  <SubscribeDialog
    v-if="editing !== null"
    :space="space.slug"
    :provider="editing"
    @saved="saved"
    @close="editing = null"
  />
  <ConfirmDialog
    :model-value="!!asking"
    :title="`Unsubscribe from ${asking && nameOf(asking)}?`"
    text="Everybody who gets the kits of this space loses the kits of the other space at once, unless they get them in another way."
    action="Unsubscribe"
    @update:model-value="asking = null"
    @confirm="asking && end(asking)"
  />
</template>

<style scoped>
ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
</style>
