<script setup lang="ts">
// The kits or the prompts of the user, in one group for each space. The groups
// fold.
import { computed, nextTick, ref, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import CatalogHead from '@/components/CatalogHead.vue'
import { useListState } from '@/composables/useListState'
import type { EntryRef } from '@/composables/useKits'
import { spaceName } from '@/composables/useSpaces'

export interface CatalogEntry extends EntryRef {
  /** The name of its space, when the user is not in it. */
  spaceName?: string
  description: string
  mandatory?: boolean
  /** Why it cannot be served; null for one that can. */
  error: string | null
  /** Its page. */
  to: RouteLocationRaw
  /** Parts of it that match the search. */
  hits?: { title: string; to: RouteLocationRaw }[]
}

const props = defineProps<{
  /** What to list: everything, or what matches the search. */
  entries: CatalogEntry[]
  /** What the entries are, in the plural: "kits". */
  noun: string
  /** Whether the entries are the answer to a search. */
  searching: boolean
  /** The open entry, if any: its group is opened. */
  current: EntryRef | null
}>()
const search = defineModel<string>('search', { required: true })

const state = useListState()

const groups = computed(() =>
  [...new Set(props.entries.map(({ space }) => space))]
    .map((space) => {
      const entries = props.entries
        .filter((entry) => entry.space === space)
        .sort((a, b) => a.name.localeCompare(b.name))
      const title = entries[0].spaceName ?? spaceName(space)
      return { space, title, entries }
    })
    .sort((a, b) => a.title.localeCompare(b.title))
)
/** Longer groups than `above` show their `first` entries only. */
const limits = computed(() =>
  groups.value.length > 1 ? { above: 10, first: 7 } : { above: 60, first: 50 }
)

// While searching, every group with hits is open; folding one is for this
// search only.
const closedInSearch = ref<Record<string, boolean>>({})
watch(
  () => props.entries,
  () => (closedInSearch.value = {})
)

const stateKey = (space: string) => `${props.noun}/${space}`

function isOpen(space: string): boolean {
  return props.searching
    ? !closedInSearch.value[space]
    : state.isOpen(stateKey(space))
}

function toggle(space: string): void {
  const open = !isOpen(space)
  if (props.searching) closedInSearch.value[space] = !open
  else state.setOpen(stateKey(space), open)
}

function shown(space: string, entries: CatalogEntry[]): CatalogEntry[] {
  const { above, first } = limits.value
  const whole =
    props.searching || state.isWhole(stateKey(space)) || entries.length <= above
  return whole ? entries : entries.slice(0, first)
}

const rowId = (space: string, index: number) =>
  `${props.noun}-${space}-${index}`

async function showMore(space: string, first: number): Promise<void> {
  state.showWhole(stateKey(space))
  await nextTick()
  document.getElementById(rowId(space, first))?.focus()
}

// Arriving by a link: the group of the open entry is open and shows it.
const list = ref<HTMLElement | null>(null)
watch(
  () => [props.current?.name, props.current?.space, props.entries.length > 0],
  async () => {
    const { current } = props
    const group = groups.value.find(({ space }) => space === current?.space)
    const at =
      group?.entries.findIndex(({ name }) => name === current?.name) ?? -1
    if (!group || at < 0 || props.searching) return
    state.setOpen(stateKey(group.space), true)
    if (at >= limits.value.first) state.showWhole(stateKey(group.space))
    await nextTick()
    list.value
      ?.querySelector('[aria-current="page"]')
      ?.scrollIntoView?.({ block: 'nearest' })
  },
  { immediate: true }
)

const announcement = computed(() => {
  if (!props.searching) return ''
  const count = props.entries.length
  const one = props.noun.slice(0, -1)
  if (!count) return `No ${one} matches your search.`
  return `${count} ${count === 1 ? `${one} matches` : `${props.noun} match`} your search.`
})
</script>

<template>
  <CatalogHead v-model:search="search" :count="entries.length" :noun="noun" />
  <p class="d-sr-only" role="status">{{ announcement }}</p>

  <p v-if="searching && !entries.length" class="px-4 text-medium-emphasis">
    Nothing matches your search.
  </p>

  <div ref="list">
    <section v-for="group in groups" :key="group.space">
      <h2 class="group-title">
        <button
          type="button"
          :aria-expanded="isOpen(group.space)"
          :aria-controls="`group-${group.space}`"
          @click="toggle(group.space)"
        >
          <v-icon
            icon="mdi-chevron-right"
            size="small"
            class="chevron"
            :class="{ turned: isOpen(group.space) }"
          />
          <span class="title">{{ group.title }}</span>
          <span class="count text-medium-emphasis">
            {{ group.entries.length
            }}<span class="d-sr-only"> {{ searching ? 'matches' : noun }}</span>
          </span>
        </button>
      </h2>
      <v-list
        v-show="isOpen(group.space)"
        :id="`group-${group.space}`"
        class="pt-0"
        :aria-label="group.title"
      >
        <template v-if="isOpen(group.space)">
          <template
            v-for="(entry, index) in shown(group.space, group.entries)"
            :key="entry.name"
          >
            <v-list-item
              v-if="entry.error !== null"
              :title="entry.name"
              :subtitle="`Cannot be loaded: ${entry.error}`"
              prepend-icon="mdi-alert"
              base-color="error"
              lines="three"
            />
            <v-list-item
              v-else
              :id="rowId(group.space, index)"
              :to="entry.to"
              color="primary"
            >
              <v-list-item-title :title="entry.description">
                {{ entry.name }}
              </v-list-item-title>
              <template v-if="entry.mandatory" #append>
                <span class="text-medium-emphasis">mandatory</span>
              </template>
            </v-list-item>
            <v-list-item
              v-for="hit in entry.hits"
              :key="hit.title"
              :to="hit.to"
              :title="hit.title"
              :active="false"
              class="pl-8 text-medium-emphasis"
            />
          </template>
          <button
            v-if="
              shown(group.space, group.entries).length < group.entries.length
            "
            type="button"
            class="more text-medium-emphasis"
            @click="showMore(group.space, limits.first)"
          >
            {{ group.entries.length - limits.first }} more
          </button>
        </template>
      </v-list>
    </section>
  </div>
</template>

<style scoped>
.group-title {
  font-size: 14px;
  line-height: 20px;
}

.group-title button,
.more {
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  cursor: pointer;
}

.group-title button {
  display: flex;
  align-items: center;
  gap: 4px;
  width: 100%;
  padding: 6px 12px 6px 12px;
  text-align: left;
}

.group-title button:focus-visible {
  outline: 2px solid rgb(var(--v-theme-primary));
  outline-offset: -2px;
}

.title {
  flex: 1 1 auto;
}

.count {
  font-weight: 400;
}

.chevron {
  transition: transform 0.15s;
}

.turned {
  transform: rotate(90deg);
}

@media (prefers-reduced-motion: reduce) {
  .chevron {
    transition: none;
  }
}

.more {
  padding: 4px 16px 4px 32px;
  text-align: left;
  width: 100%;
}

.more:hover {
  text-decoration: underline;
}

.more:focus-visible {
  outline: 2px solid rgb(var(--v-theme-primary));
  outline-offset: -2px;
}
</style>
