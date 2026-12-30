<script setup lang="ts">
// The runners of a space, for its managers, or the shared ones, for admins.
import { onUnmounted, ref } from 'vue'

import CodeSnippet from '@/components/CodeSnippet.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import FormDialog from '@/components/FormDialog.vue'
import ListRow from '@/components/ListRow.vue'
import ListSection from '@/components/ListSection.vue'
import { useRowRemoval } from '@/composables/useRowRemoval'
import { useRows } from '@/composables/useRows'
import { useRunners } from '@/composables/useRunners'
import { formatDateTime } from '@/format'
import type { NewRunner, Runner } from '@/types/source'

const HEADING = 'space-runners'
const REFRESH_MS = 15_000

const props = defineProps<{
  /** The short name of the space; null for the shared runners. */
  space: string | null
  /** One sentence below the title. */
  note: string
}>()

const { getRunners, createRunner, deleteRunner } = useRunners(props.space)
const { rows: runners, loaded, error, refresh } = useRows(getRunners)
const { asking, failed, remove } = useRowRemoval<Runner>(HEADING)

const naming = ref(false)
const name = ref('')
const created = ref<NewRunner | null>(null)

/** The command that starts a runner in a container. */
const command = ({ token }: NewRunner) =>
  [
    'docker run --detach --restart unless-stopped --name runner',
    `--env PURVEYOR_RUNNER_SERVER=${window.location.origin}/api/runner`,
    `--env PURVEYOR_RUNNER_TOKEN=${token}`,
    '--volume ./runner.toml:/etc/purveyor/runner.toml:ro',
    'ghcr.io/exhuma/purveyor-runner:0.4.0 --config /etc/purveyor/runner.toml',
  ].join(' \\\n  ')

function state({ online, last_seen_at }: Runner): string {
  if (online) return 'online'
  if (!last_seen_at) return 'has never connected'
  return `offline since ${formatDateTime(last_seen_at)}`
}

/** What it can read, as it said itself. */
function offers({ hosts, folders, credentials }: Runner): string[] {
  return [
    `servers: ${hosts.join(', ') || 'none'}`,
    ...(folders.length ? [`folders: ${folders.join(', ')}`] : []),
    ...(credentials.length ? [`tokens: ${credentials.join(', ')}`] : []),
  ]
}

async function create(): Promise<void> {
  created.value = await createRunner(name.value.trim())
  naming.value = false
  await refresh()
}

function start(): void {
  name.value = ''
  naming.value = true
}

function onDelete({ id }: Runner): Promise<void> {
  return remove(id, async () => {
    await deleteRunner(id)
    if (created.value?.id === id) created.value = null
    await refresh()
  })
}

// A new runner comes online while somebody watches.
const timer = setInterval(() => created.value && refresh(), REFRESH_MS)
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <ListSection
    :heading-id="HEADING"
    title="Runners"
    :count="runners.length"
    :note="note"
  >
    <template #action>
      <v-btn color="primary" @click="start">New runner</v-btn>
    </template>

    <ListRow
      v-for="runner in runners"
      :key="runner.id"
      :title="runner.name"
      :error="failed.key === runner.id ? failed.text : undefined"
    >
      <v-icon
        :icon="runner.online ? 'mdi-circle' : 'mdi-circle-outline'"
        :color="runner.online ? 'success' : undefined"
        size="x-small"
      />
      {{ state(runner) }}
      <template v-if="space !== null && runner.shared"> · shared</template>
      <template v-if="runner.built_in"> · part of this server</template>
      <div v-if="runner.adapters.length">
        reads {{ offers(runner).join(' · ') }}
      </div>
      <template v-if="runner.shared === (space === null)" #action>
        <v-btn
          class="text-medium-emphasis font-weight-regular"
          :aria-label="`Delete the runner ${runner.name}`"
          @click="asking = runner"
        >
          Delete
        </v-btn>
      </template>
    </ListRow>
    <ListRow v-if="loaded && !runners.length" title="No runner.">
      Nothing can read the sources until there is one.
    </ListRow>
  </ListSection>
  <v-alert v-if="error" type="error" class="mt-2" :text="error" />
  <div v-if="created" class="mt-4" role="status">
    <strong>
      Start {{ created.name }} with this command now. Its token won't be shown
      again.
    </strong>
    <CodeSnippet :code="command(created)" />
    <p class="mt-2 text-medium-emphasis">
      It reads only from the servers and folders that
      <a
        href="/docs/operator/sources.html"
        target="_blank"
        rel="noopener"
        class="text-primary"
        >its configuration</a
      >
      lists. Write this file, <code>runner.toml</code>, first.
    </p>
  </div>

  <FormDialog
    v-if="naming"
    title="New runner"
    action="Create runner"
    :disabled="!name.trim()"
    :submit="create"
    @close="naming = false"
  >
    <v-text-field
      v-model="name"
      label="Name"
      hint="For example the machine it will run on."
      persistent-hint
      autocomplete="off"
      autofocus
    />
    <p>
      A runner is a program that you start on a machine that reaches the sources
      and this server.
    </p>
  </FormDialog>
  <ConfirmDialog
    :model-value="!!asking"
    :title="`Delete the runner ${asking?.name}?`"
    text="Its token stops working at once. Sources that only this runner can read are no longer updated."
    action="Delete"
    @update:model-value="asking = null"
    @confirm="asking && onDelete(asking)"
  />
</template>
