<script setup lang="ts">
// The kits, in groups that fold: the user's own, those of each of their teams,
// what these subscribe to and the company-wide ones.
import { computed, nextTick, ref, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

import CatalogHead from '@/components/CatalogHead.vue'
import { useKitListState } from '@/composables/useKitListState'
import { kitRoute } from '@/composables/useKits'
import { useTeams } from '@/composables/useTeams'
import {
  FIRST_PART,
  FIRST_PART_UNFOLDED,
  SHORT_GROUP,
  groupKeyOf,
  groupKits,
} from '@/kitGroups'
import type { KitInfo } from '@/types/kit'

export interface KitEntry {
  kit: KitInfo
  /** Parts of the kit that match the search. */
  hits?: { title: string; to: RouteLocationRaw }[]
}

const props = defineProps<{
  /** The kits to list: all of them, or those that match the search. */
  entries: KitEntry[]
  /** Whether the entries are the answer to a search. */
  searching: boolean
  /** Whether the first load has finished. */
  loaded: boolean
  /** The open kit, if any: its group is opened. */
  current: Pick<KitInfo, 'name' | 'private'> | null
}>()
const emit = defineEmits<{
  /** The user wants to add a kit. */
  create: []
}>()
const search = defineModel<string>('search', { required: true })

const { teams } = useTeams()
const state = useKitListState()

const groups = computed(() =>
  groupKits(
    props.entries.map((entry) => entry.kit),
    teams.value
  )
)
const hitsOf = computed(
  () => new Map(props.entries.map(({ kit, hits }) => [kit, hits]))
)
// Nothing worth folding: show it as one list, as before the teams.
const folding = computed(() => groups.value.some((group) => !group.open))
const limits = computed(() =>
  folding.value
    ? { above: SHORT_GROUP, first: FIRST_PART }
    : { above: FIRST_PART_UNFOLDED + 10, first: FIRST_PART_UNFOLDED }
)

// While searching, every group with hits is open; folding one is for this
// search only.
const closedInSearch = ref<Record<string, boolean>>({})
watch(
  () => props.entries,
  () => (closedInSearch.value = {})
)

function isOpen(key: string, fallback: boolean): boolean {
  return props.searching
    ? !closedInSearch.value[key]
    : state.isOpen(key, fallback)
}

function toggle(key: string, fallback: boolean): void {
  const open = !isOpen(key, fallback)
  if (props.searching) closedInSearch.value[key] = !open
  else state.setOpen(key, open)
}

function shown(key: string, kits: KitInfo[]): KitInfo[] {
  const { above, first } = limits.value
  const whole = props.searching || state.isWhole(key) || kits.length <= above
  return whole ? kits : kits.slice(0, first)
}

const rowId = (key: string, index: number) => `kit-${key}-${index}`

async function showMore(key: string, first: number): Promise<void> {
  state.showWhole(key)
  await nextTick()
  document.getElementById(rowId(key, first))?.focus()
}

// Arriving by a link: the open kit's group is open and shows the kit.
const list = ref<HTMLElement | null>(null)
watch(
  () => [props.current?.name, props.current?.private, props.loaded],
  async () => {
    const { current } = props
    const found = props.entries.find(
      ({ kit }) => kit.name === current?.name && kit.private === current.private
    )
    if (!found || props.searching) return
    const key = groupKeyOf(found.kit)
    const kits = groups.value.find((group) => group.key === key)?.kits ?? []
    state.setOpen(key, true)
    if (kits.indexOf(found.kit) >= limits.value.first) state.showWhole(key)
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
  return count
    ? `${count} ${count === 1 ? 'kit matches' : 'kits match'} your search.`
    : 'No kit matches your search.'
})
</script>

<template>
  <CatalogHead
    v-model:search="search"
    :count="entries.length"
    noun="kits"
    @create="emit('create')"
  />
  <p class="d-sr-only" role="status">{{ announcement }}</p>

  <p v-if="loaded && !entries.length" class="px-4 text-medium-emphasis">
    {{ searching ? 'Nothing matches your search.' : 'There are no kits yet.' }}
  </p>

  <div ref="list" class="groups">
    <section v-for="group in groups" :key="group.key" class="group">
      <h2 v-if="groups.length > 1" class="group-title">
        <button
          type="button"
          :aria-expanded="isOpen(group.key, group.open)"
          :aria-controls="`group-${group.key}`"
          @click="toggle(group.key, group.open)"
        >
          <v-icon
            icon="mdi-chevron-right"
            size="small"
            class="chevron"
            :class="{ turned: isOpen(group.key, group.open) }"
          />
          <span class="title">{{ group.title }}</span>
          <span class="count text-medium-emphasis">
            {{ group.kits.length
            }}<span class="d-sr-only">
              {{ searching ? 'matches' : 'kits' }}</span
            >
          </span>
        </button>
      </h2>
      <v-list
        v-show="groups.length < 2 || isOpen(group.key, group.open)"
        :id="`group-${group.key}`"
        class="pt-0"
        :aria-label="group.title"
      >
        <template v-if="groups.length < 2 || isOpen(group.key, group.open)">
          <template
            v-for="(kit, index) in shown(group.key, group.kits)"
            :key="`${kit.private}/${kit.name}`"
          >
            <v-list-item
              v-if="kit.broken"
              :title="kit.name"
              :subtitle="`Cannot be loaded: ${kit.error ?? 'unknown error'}`"
              prepend-icon="mdi-alert"
              base-color="error"
              lines="three"
            />
            <v-list-item
              v-else
              :id="rowId(group.key, index)"
              :to="kitRoute(kit)"
              color="primary"
            >
              <v-list-item-title :title="kit.description">
                {{ kit.name }}
              </v-list-item-title>
              <template v-if="kit.mandatory" #append>
                <span class="text-medium-emphasis">mandatory</span>
              </template>
            </v-list-item>
            <v-list-item
              v-for="hit in hitsOf.get(kit)"
              :key="hit.title"
              :to="hit.to"
              :title="hit.title"
              :active="false"
              class="pl-8 text-medium-emphasis"
            />
          </template>
          <button
            v-if="shown(group.key, group.kits).length < group.kits.length"
            type="button"
            class="more text-medium-emphasis"
            @click="showMore(group.key, limits.first)"
          >
            {{ group.kits.length - limits.first }} more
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
