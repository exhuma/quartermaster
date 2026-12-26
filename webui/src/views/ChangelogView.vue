<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import MarkdownView from '@/components/MarkdownView.vue'
import { formatDate } from '@/format'
import {
  useChangelog,
  type ChangelogEntry,
  type ChangelogRelease,
} from '@/composables/useChangelog'

const { releases, error, loaded, fetchChangelog } = useChangelog()

onMounted(fetchChangelog)

// --- Audience ("[MCP]" / "[UI]" / ...) ------------------------------------
// Each entry's subject is authored with a leading audience marker (see
// changelog.in). We surface it as a filterable chip and strip it from the
// displayed subject.
interface Audience {
  key: string
  label: string
}

const AUDIENCES: Audience[] = [
  { key: 'MCP', label: 'MCP' },
  { key: 'UI', label: 'Web UI' },
  { key: 'API', label: 'REST API' },
  { key: 'Ops', label: 'Ops' },
  { key: 'Security', label: 'Security' },
]

const AUDIENCE_BY_KEY = new Map(AUDIENCES.map((a) => [a.key, a]))

function audienceOf(entry: ChangelogEntry): Audience | null {
  const match = entry.subject.match(/^\[([^\]]+)\]/)
  return (match && AUDIENCE_BY_KEY.get(match[1])) || null
}

function subjectText(entry: ChangelogEntry): string {
  return entry.subject.replace(/^\[[^\]]+\]\s*/, '')
}

// Only offer filters for audiences actually present in the data.
const availableAudiences = computed<Audience[]>(() => {
  const present = new Set<string>()
  for (const release of releases.value) {
    for (const entry of release.logs) {
      const a = audienceOf(entry)
      if (a) present.add(a.key)
    }
  }
  return AUDIENCES.filter((a) => present.has(a.key))
})

// `null` = show everything.
const selectedAudience = ref<string | null>(null)

// New things first, then what may need action, then the rest.
const TYPES = [
  'added',
  'changed',
  'deprecated',
  'removed',
  'fixed',
  'security',
  'support',
  'doc',
]

// Entries of one type stand together, the highlighted ones first. The sort is
// stable, so the order in changelog.in decides between equals.
function inOrder(a: ChangelogEntry, b: ChangelogEntry): number {
  return (
    TYPES.indexOf(a.type) - TYPES.indexOf(b.type) ||
    Number(b.is_highlight) - Number(a.is_highlight)
  )
}

function visibleEntries(release: ChangelogRelease): ChangelogEntry[] {
  return release.logs
    .filter((entry) => {
      if (entry.is_internal) return false
      if (!selectedAudience.value) return true
      return audienceOf(entry)?.key === selectedAudience.value
    })
    .sort(inOrder)
}

// Releases with at least one visible entry under the current filter.
const visibleReleases = computed(() =>
  releases.value
    .map((release) => ({ release, entries: visibleEntries(release) }))
    .filter((r) => r.entries.length > 0)
)

// --- Rendering helpers -----------------------------------------------------
function releaseTitle(release: ChangelogRelease): string {
  // A null date marks the not-yet-tagged group.
  return release.meta.date ? release.meta.version : 'Unreleased'
}
</script>

<template>
  <div class="page changelog">
    <header class="d-flex align-center flex-wrap ga-3 mb-4">
      <h1>Changelog</h1>
      <v-spacer />
      <v-select
        v-if="availableAudiences.length"
        v-model="selectedAudience"
        :items="[{ key: null, label: 'Everything' }, ...availableAudiences]"
        item-title="label"
        item-value="key"
        label="Show"
        max-width="180"
      />
    </header>

    <v-alert v-if="error" type="error" :text="error" />
    <p v-else-if="!loaded" class="text-medium-emphasis">Loading…</p>
    <p v-else-if="!visibleReleases.length" class="text-medium-emphasis">
      There are no changes to show.
    </p>

    <section
      v-for="{ release, entries } in visibleReleases"
      :key="release.meta.version"
      class="mb-8"
    >
      <h2>
        {{ releaseTitle(release) }}
        <span class="text-medium-emphasis">
          {{ formatDate(release.meta.date) }}
        </span>
      </h2>
      <MarkdownView :source="release.meta.notes" class="mb-2" />

      <details v-for="(entry, i) in entries" :key="i">
        <summary>
          <span class="kind text-medium-emphasis">{{ entry.type }}</span>
          <MarkdownView
            :source="subjectText(entry)"
            inline
            :class="{ 'font-weight-bold': entry.is_highlight }"
          />
          <span class="text-medium-emphasis">{{
            audienceOf(entry)?.label
          }}</span>
        </summary>
        <div class="detail">
          <MarkdownView :source="entry.detail" />
          <a
            v-for="(url, j) in entry.issue_urls"
            :key="url"
            :href="url"
            target="_blank"
            rel="noopener noreferrer"
            class="text-primary mr-2"
            >#{{ entry.issue_ids[j] }}</a
          >
        </div>
      </details>
    </section>
  </div>
</template>

<style scoped>
.changelog {
  max-width: 900px;
}

summary {
  display: grid;
  grid-template-columns: 80px minmax(0, 1fr) max-content;
  gap: 12px;
  padding: 5px 0;
  border-bottom: 1px solid rgb(var(--v-border-color));
  cursor: pointer;
}

.detail {
  padding: 8px 0 16px 92px;
}
</style>
