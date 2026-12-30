<script setup lang="ts">
// Where the kits and prompts of a space come from, for its managers.
import { computed, ref, watch } from 'vue'

import ConfirmDialog from '@/components/ConfirmDialog.vue'
import ListRow from '@/components/ListRow.vue'
import ListSection from '@/components/ListSection.vue'
import SourceDialog from '@/components/spaces/SourceDialog.vue'
import SourceState from '@/components/spaces/SourceState.vue'
import { useRowRemoval } from '@/composables/useRowRemoval'
import { useSources } from '@/composables/useSources'
import type { Space } from '@/types/space'
import type { Adapter, Source, SourceChange } from '@/types/source'

const HEADING = 'space-sources'

const props = defineProps<{ space: Space }>()
const emit = defineEmits<{
  /** The kits and prompts of the space may be others now. */
  changed: []
}>()

const {
  sources,
  loaded,
  error,
  addSource,
  changeSource,
  removeSource,
  syncSource,
  orderSources,
} = useSources(props.space.slug)
// Every change of a row fails and shows its reason in the same way.
const { asking, failed, remove: change } = useRowRemoval<Source>(HEADING)

// Which sources there are, in which order, and when each was last read.
const state = computed(() =>
  loaded.value
    ? sources.value
        .map(({ id, last_sync_at }) => `${id} ${last_sync_at}`)
        .join()
    : null
)
watch(state, (_, before) => before !== null && emit('changed'))

const adding = ref(false)
const changing = ref<Source | null>(null)

function placeOf({ adapter, settings }: Source): string {
  if (adapter === 'folder') return `Folder ${settings.folder}`
  if (adapter === 'git') return settings.url ?? ''
  const parts = [...(settings.groups ?? []), ...(settings.projects ?? [])]
  return `${settings.url}: ${parts.join(', ')}`
}

async function save(source: SourceChange, adapter: Adapter): Promise<void> {
  if (changing.value) await changeSource(changing.value.id, source)
  else await addSource(adapter, source)
  close()
}

function close(): void {
  adding.value = false
  changing.value = null
}

/** Swap a source with the one *by* places after it. */
function move(source: Source, by: -1 | 1): Promise<void> {
  const order = sources.value.map(({ id }) => id)
  const at = order.indexOf(source.id)
  ;[order[at], order[at + by]] = [order[at + by], order[at]]
  return change(source.id, () => orderSources(order))
}
</script>

<template>
  <ListSection
    :heading-id="HEADING"
    title="Sources"
    :count="sources.length"
    note="The kits and prompts of the space come from here. Change them there, and a runner brings them over."
  >
    <template #action>
      <v-btn color="primary" @click="adding = true">Add a source</v-btn>
    </template>

    <ListRow
      v-for="(source, index) in sources"
      :key="source.id"
      :title="source.name"
      :error="failed.key === source.id ? failed.text : undefined"
    >
      <div class="place">{{ placeOf(source) }}</div>
      <SourceState :source="source" />
      <template #action>
        <v-menu>
          <template #activator="{ props: menu }">
            <v-btn v-bind="menu" :aria-label="`Change ${source.name}`">
              Change
            </v-btn>
          </template>
          <v-list>
            <v-list-item
              title="Read now"
              @click="change(source.id, () => syncSource(source.id))"
            />
            <v-list-item title="Settings" @click="changing = source" />
            <v-list-item
              v-if="index > 0"
              title="Move up"
              @click="move(source, -1)"
            />
            <v-list-item
              v-if="index < sources.length - 1"
              title="Move down"
              @click="move(source, 1)"
            />
            <v-list-item title="Remove" @click="asking = source" />
          </v-list>
        </v-menu>
      </template>
    </ListRow>
    <ListRow v-if="loaded && !sources.length" title="No source yet." />
  </ListSection>
  <v-alert v-if="error" type="error" class="mt-2" :text="error" />

  <SourceDialog
    v-if="adding || changing"
    :space="space.slug"
    :source="changing ?? undefined"
    :save="save"
    @close="close"
  />
  <ConfirmDialog
    :model-value="!!asking"
    :title="`Remove ${asking?.name}?`"
    text="The space loses the kits and prompts that come from here. Nothing changes in the source itself."
    action="Remove"
    @update:model-value="asking = null"
    @confirm="asking && change(asking.id, removeSource.bind(null, asking.id))"
  />
</template>

<style scoped>
.place {
  overflow-wrap: anywhere;
}
</style>
