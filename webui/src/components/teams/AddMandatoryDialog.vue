<script setup lang="ts">
// Finds a kit and makes it mandatory. Choosing one is the action: it can be
// undone on the page.
import { computed, ref } from 'vue'

import { errorMessage } from '@/api'
import MarkdownView from '@/components/MarkdownView.vue'
import { useRemoteSearch } from '@/composables/useRemoteSearch'
import { SEARCH_LIMIT, useTeamCatalog } from '@/composables/useTeamCatalog'
import { sourceText } from '@/format'
import type { TeamPage } from '@/types/team'

const props = defineProps<{ page: TeamPage }>()
const emit = defineEmits<{
  /** The kit is mandatory now. */
  added: [page: TeamPage, address: string]
  /** The user left without a choice. */
  close: []
}>()

const catalog = useTeamCatalog(props.page.id)
const { query, results, pending, error } = useRemoteSearch(
  catalog.findCandidates
)
const adding = ref(false)
const failure = ref('')

const audience = computed(() =>
  props.page.id === null ? 'everyone' : `the agents of ${props.page.title}`
)
const status = computed(() => {
  if (pending.value) return 'Searching…'
  const count = results.value.length
  if (!count) {
    return query.value
      ? 'No kit matches, or it is mandatory already.'
      : 'There is no other kit to add.'
  }
  if (count === SEARCH_LIMIT) return `The first ${count} kits. Search for more.`
  return count === 1 ? '1 kit' : `${count} kits`
})

async function add(address: string): Promise<void> {
  adding.value = true
  failure.value = ''
  try {
    emit('added', await catalog.makeMandatory(address), address)
  } catch (err) {
    failure.value = errorMessage(err)
  } finally {
    adding.value = false
  }
}
</script>

<template>
  <v-dialog
    model-value
    max-width="640"
    scrollable
    @update:model-value="emit('close')"
  >
    <v-card title="Add mandatory kit">
      <v-card-text class="flex-grow-0 flex-shrink-0 pb-2">
        <p class="mb-3">
          The kit you choose becomes mandatory for {{ audience }}.
        </p>
        <v-text-field
          v-model="query"
          label="Search kits"
          type="search"
          maxlength="200"
          clearable
          autofocus
        />
        <p
          class="mt-2"
          :class="failure || error ? 'text-error' : 'text-medium-emphasis'"
          role="status"
        >
          {{ failure || error || status }}
        </p>
      </v-card-text>
      <v-card-text class="results">
        <ul aria-label="Kits">
          <li v-for="kit in results" :key="kit.address">
            <button
              class="result"
              type="button"
              :disabled="adding"
              @click="add(kit.address)"
            >
              <span class="name">{{ kit.address }}</span>
              <span class="text-medium-emphasis">
                {{ sourceText(kit.source) }}
              </span>
              <MarkdownView
                :source="kit.description"
                inline
                class="description text-medium-emphasis"
              />
            </button>
          </li>
        </ul>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn @click="emit('close')">Cancel</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<style scoped>
/* Always as high, so that nothing moves while the results change. */
.results {
  height: 420px;
  padding-top: 0;
}

ul {
  list-style: none;
  margin: 0;
  padding: 0;
}

li {
  border-bottom: 1px solid rgb(var(--v-border-color));
}

.result {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  column-gap: 16px;
  width: 100%;
  padding: 6px 4px;
  border: 0;
  color: inherit;
  font: inherit;
  text-align: start;
  background: none;
}

.result:hover,
.result:focus-visible {
  background: rgb(var(--v-theme-surface-variant));
}

.name {
  overflow-wrap: anywhere;
}

.description {
  grid-column: 1 / -1;
}
</style>
