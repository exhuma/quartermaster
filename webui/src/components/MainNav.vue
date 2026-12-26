<script setup lang="ts">
// The main pages in the app bar. Entries that do not fit go into "More", from
// the end of the list. The open page always stays in the bar.
import { computed, onBeforeUnmount, onMounted, ref, useTemplateRef } from 'vue'
import type { RouteLocationRaw } from 'vue-router'

export interface NavEntry {
  title: string
  to: RouteLocationRaw
  /** Names of the routes that mark this entry as open. */
  pages: string[]
}

const props = defineProps<{
  /** All entries, the most important first: the last ones move out first. */
  entries: NavEntry[]
  /** Name of the open route. */
  page: string
}>()

const nav = useTemplateRef<HTMLElement>('nav')
const ruler = useTemplateRef<HTMLElement>('ruler')

// Everything fits until it is measured.
const room = ref(Infinity)
const gap = ref(0)
// One width for each entry, then the width of "More".
const widths = ref<number[]>([])

const widthOf = (element: Element) => element.getBoundingClientRect().width

const observer = new ResizeObserver(() => {
  if (!nav.value || !ruler.value) return
  room.value = widthOf(nav.value)
  gap.value = parseFloat(getComputedStyle(ruler.value).columnGap) || 0
  widths.value = [...ruler.value.children].map(widthOf)
})

// The ruler changes size with the entries and the font.
onMounted(() => {
  observer.observe(nav.value!)
  observer.observe(ruler.value!)
})
onBeforeUnmount(() => observer.disconnect())

const current = computed(() =>
  props.entries.find(({ pages }) => pages.includes(props.page))
)

const shown = computed(() => {
  const { entries } = props
  const fits = (list: NavEntry[], more: number) =>
    list.reduce(
      (sum, entry) =>
        sum + gap.value + (widths.value[entries.indexOf(entry)] ?? 0),
      more
    ) <=
    room.value + (more ? 0 : gap.value)

  if (fits(entries, 0)) return entries
  const more = widths.value[entries.length] ?? 0
  for (let count = entries.length - 1; count > 0; count--) {
    const list = entries.filter(
      (entry, index) => index < count || entry === current.value
    )
    if (fits(list, more)) return list
  }
  return entries.filter((entry) => entry === current.value)
})

const hidden = computed(() =>
  props.entries.filter((entry) => !shown.value.includes(entry))
)
</script>

<template>
  <nav ref="nav" class="app-nav" aria-label="Main">
    <router-link
      v-for="entry in shown"
      :key="entry.title"
      :to="entry.to"
      class="entry"
      :class="{ current: entry === current }"
    >
      {{ entry.title }}
    </router-link>
    <v-menu v-if="hidden.length">
      <template #activator="{ props: activator }">
        <button v-bind="activator" type="button" class="entry">
          More<v-icon icon="mdi-chevron-down" size="18" />
        </button>
      </template>
      <v-list>
        <v-list-item
          v-for="entry in hidden"
          :key="entry.title"
          :title="entry.title"
          :to="entry.to"
        />
      </v-list>
    </v-menu>

    <!-- Never visible: holds every entry at its widest, to measure them. -->
    <div ref="ruler" class="ruler" aria-hidden="true">
      <span v-for="entry in entries" :key="entry.title" class="entry current">{{
        entry.title
      }}</span>
      <span class="entry"
        >More<v-icon icon="mdi-chevron-down" size="18"
      /></span>
    </div>
  </nav>
</template>

<style scoped>
.app-nav {
  position: relative;
  flex: 1 1 0;
  min-width: 0;
}

.app-nav,
.ruler {
  display: flex;
  gap: 20px;
}

.ruler {
  position: absolute;
  visibility: hidden;
}

.entry {
  display: flex;
  align-items: center;
  flex: none;
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  line-height: 44px;
  opacity: var(--v-medium-emphasis-opacity);
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
}

.entry:hover,
.entry[aria-expanded='true'],
.entry.current {
  opacity: 1;
}

.entry.current {
  font-weight: 600;
  box-shadow: inset 0 -2px rgb(var(--v-theme-primary));
}

@media (max-width: 600px) {
  .app-nav {
    margin-left: 12px;
  }

  .app-nav,
  .ruler {
    gap: 14px;
  }
}
</style>
