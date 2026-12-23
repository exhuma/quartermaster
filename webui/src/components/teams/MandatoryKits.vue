<script setup lang="ts">
// What the agents of a catalog get: the mandatory kits, one row each, and the
// number of all others. A kit taken off the list keeps its row until the page
// is opened again, so that it can be put back.
import { computed, nextTick, ref } from 'vue'

import { errorMessage } from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import AddMandatoryDialog from '@/components/teams/AddMandatoryDialog.vue'
import MandatoryState from '@/components/teams/MandatoryState.vue'
import TeamRow from '@/components/teams/TeamRow.vue'
import TeamSection from '@/components/teams/TeamSection.vue'
import { teamKitRoute } from '@/composables/useKits'
import { useTeamCatalog } from '@/composables/useTeamCatalog'
import type { MandatoryKit, TeamPage, UnseenEntry } from '@/types/team'

const HEADING = 'agents-get'

const props = defineProps<{
  page: TeamPage
  /** Whether the user can change the list here. */
  canEdit: boolean
}>()
const emit = defineEmits<{
  /** The list was changed; `message` says how. */
  changed: [page: TeamPage, message: string]
}>()

interface Row {
  address: string
  kit?: MandatoryKit
  unseen?: UnseenEntry
  /** Taken off the list just now. */
  removed?: boolean
}

const catalog = useTeamCatalog(props.page.id)
const adding = ref(false)
const addButton = ref<{ $el: HTMLElement } | null>(null)
const discarding = ref<Row | null>(null)
const removed = ref(new Map<string, MandatoryKit>())
const busy = ref('')
const failed = ref({ address: '', text: '' })

const gets = computed(() => props.page.agents_get)
const stillMandatory = computed(
  () => new Set(gets.value.mandatory.map((kit) => kit.address))
)

/** The catalog's own entries, then those every team has; each by name. */
const rows = computed<Row[]>(() => {
  const own: Row[] = [
    ...gets.value.unseen.map((unseen) => ({ address: unseen.address, unseen })),
    ...[...removed.value.values()].map((kit) => ({
      address: kit.address,
      kit,
      removed: true,
    })),
  ]
  const others: Row[] = []
  for (const kit of gets.value.mandatory) {
    if (removed.value.has(kit.address)) continue
    const mine = kit.mandatory_by.some((list) => list.team === props.page.id)
    ;(mine ? own : others).push({ address: kit.address, kit })
  }
  const byName = (a: Row, b: Row) => a.address.localeCompare(b.address)
  return [...own.sort(byName), ...others.sort(byName)]
})

const others = computed(() => {
  const count = gets.value.other_kits
  const kits = count === 1 ? 'kit' : 'kits'
  return rows.value.length ? `and ${count} other ${kits}` : `${count} ${kits}`
})

const rowId = (address: string) => `mandatory-${address}`

async function focus(id: string): Promise<void> {
  await nextTick()
  document.getElementById(id)?.focus()
}

async function change(
  address: string,
  work: () => Promise<TeamPage>,
  done: (page: TeamPage) => string
): Promise<void> {
  busy.value = address
  failed.value = { address: '', text: '' }
  try {
    const page = await work()
    emit('changed', page, done(page))
  } catch (err) {
    failed.value = { address, text: errorMessage(err) }
  } finally {
    busy.value = ''
  }
}

async function remove(kit: MandatoryKit): Promise<void> {
  const { address } = kit
  await change(
    address,
    () => catalog.stopMandatory(address),
    (page) => {
      removed.value.set(address, kit)
      return page.agents_get.mandatory.some((k) => k.address === address)
        ? `${address} is still mandatory for everyone.`
        : `${address} is no longer mandatory.`
    }
  )
  await focus(rowId(address))
}

async function putBack(event: MouseEvent, address: string): Promise<void> {
  // The second half of a double click on "Remove", which was in this place.
  if (event.detail > 1) return
  await change(
    address,
    () => catalog.makeMandatory(address),
    () => {
      removed.value.delete(address)
      return `${address} is mandatory again.`
    }
  )
  await focus(rowId(address))
}

/** Remove an entry that cannot be put back, because agents cannot get it. */
async function discard({ address }: Row): Promise<void> {
  await change(
    address,
    () => catalog.stopMandatory(address),
    () => `${address} is off the list.`
  )
  await focus(failed.value.address ? rowId(address) : HEADING)
}

async function added(page: TeamPage, address: string): Promise<void> {
  removed.value.delete(address)
  emit('changed', page, `${address} is now mandatory.`)
  adding.value = false
  await focus(rowId(address))
}

async function closeDialog(): Promise<void> {
  adding.value = false
  await nextTick()
  addButton.value?.$el.focus()
}

function onRemove(row: Row): void {
  if (row.kit && !row.kit.broken) void remove(row.kit)
  else discarding.value = row
}
</script>

<template>
  <TeamSection
    :heading-id="HEADING"
    title="What agents get"
    :count="gets.mandatory.length + gets.other_kits"
    note="Mandatory kits first, then whatever matches the task."
  >
    <template #action>
      <v-btn
        v-if="canEdit"
        ref="addButton"
        color="primary"
        @click="adding = true"
      >
        Add mandatory kit
      </v-btn>
    </template>

    <TeamRow
      v-for="row in rows"
      :id="rowId(row.address)"
      :key="row.address"
      :title="row.address"
      :to="row.kit && teamKitRoute(row.address, row.kit.source)"
      :description="row.kit?.description"
      :error="failed.address === row.address ? failed.text : undefined"
    >
      <template v-if="row.removed">
        {{
          stillMandatory.has(row.address)
            ? 'still mandatory for everyone'
            : 'no longer mandatory'
        }}
      </template>
      <MandatoryState
        v-else
        :kit="row.kit"
        :unseen="row.unseen"
        :team="page.id"
      />
      <template #action>
        <v-btn
          v-if="row.removed"
          color="primary"
          :disabled="busy === row.address"
          :aria-label="`Undo: make ${row.address} mandatory again`"
          @click="putBack($event, row.address)"
        >
          Undo
        </v-btn>
        <v-btn
          v-else-if="canEdit && (row.unseen || row.kit?.removable)"
          class="text-medium-emphasis font-weight-regular"
          :disabled="busy === row.address"
          :aria-label="`Remove ${row.address}`"
          @click="onRemove(row)"
        >
          Remove
        </v-btn>
      </template>
    </TeamRow>
    <TeamRow v-if="!rows.length" title="No kit is mandatory yet." />
    <TeamRow v-if="gets.other_kits" :title="others">
      {{ gets.other_kits === 1 ? 'when it matches' : 'when they match' }} the
      task
      <template #action>
        <v-btn color="primary" :to="{ name: 'kits' }">Browse kits</v-btn>
      </template>
    </TeamRow>
  </TeamSection>

  <AddMandatoryDialog
    v-if="adding"
    :page="page"
    @added="added"
    @close="closeDialog"
  />
  <ConfirmDialog
    :model-value="!!discarding"
    title="Remove this kit from the list?"
    :text="`Agents do not get ${discarding?.address} now. If it comes back, you have to add it again.`"
    action="Remove"
    @update:model-value="discarding = null"
    @confirm="discarding && discard(discarding)"
  />
</template>
