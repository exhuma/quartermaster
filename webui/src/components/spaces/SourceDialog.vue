<script setup lang="ts">
// Adds a source to a space, or changes one. The fields depend on the kind of
// source, which cannot change later.
import { computed, onMounted, ref } from 'vue'

import FormDialog from '@/components/FormDialog.vue'
import { useRunners } from '@/composables/useRunners'
import { isIncomplete, sourceChange, sourceForm } from '@/sourceForm'
import type { Adapter, Runner, Source, SourceChange } from '@/types/source'

const props = defineProps<{
  /** The short name of the space. */
  space: string
  /** The source to change; none to add one. */
  source?: Source
  save: (source: SourceChange, adapter: Adapter) => Promise<void>
}>()
const emit = defineEmits<{ close: [] }>()

const KINDS = [
  { value: 'git', title: 'Git repository' },
  { value: 'gitlab', title: 'GitLab groups and projects' },
  { value: 'folder', title: 'Folder on a runner' },
]

const form = ref(sourceForm(props.source))

// What the runners offer is only proposed: they may offer more later.
const runners = ref<Runner[]>([])
onMounted(async () => {
  runners.value = await useRunners(props.space)
    .getRunners()
    .catch(() => [])
})
const offered = (what: 'folders' | 'credentials') =>
  [...new Set(runners.value.flatMap((runner) => runner[what]))].sort()

const credentials = computed(() => [
  { value: 'none', title: 'None: everybody can read it' },
  ...(props.source?.credential.kind === 'stored'
    ? [{ value: 'keep', title: 'The one that is stored here' }]
    : []),
  { value: 'stored', title: 'A token that I enter' },
  { value: 'runner', title: 'A token that a runner has' },
])

const runnerChoices = computed(() => {
  const known = runners.value.map(({ id, name }) => ({
    value: id,
    title: name,
  }))
  const chosen = form.value.runnerId
  return [
    { value: null, title: 'Any runner that can read it' },
    ...known,
    ...(chosen && !known.some(({ value }) => value === chosen)
      ? [{ value: chosen, title: 'A runner that is gone' }]
      : []),
  ]
})
</script>

<template>
  <FormDialog
    :title="source ? `Change ${source.name}` : 'Add a source'"
    :action="source ? 'Save and read' : 'Add source'"
    :disabled="isIncomplete(form)"
    :submit="() => save(sourceChange(form), form.adapter)"
    @close="emit('close')"
  >
    <v-select
      v-if="!source"
      v-model="form.adapter"
      :items="KINDS"
      label="Kind of source"
    />
    <v-text-field v-model="form.name" label="Name" autocomplete="off" />

    <v-combobox
      v-if="form.adapter === 'folder'"
      v-model="form.folder"
      :items="offered('folders')"
      label="Folder"
      hint="Its name in the configuration of a runner, not its path."
      persistent-hint
    />
    <template v-else>
      <v-text-field
        v-model="form.url"
        :label="form.adapter === 'git' ? 'Address' : 'Address of GitLab'"
        :placeholder="
          form.adapter === 'git'
            ? 'https://git.example.com/team/kits.git'
            : 'https://gitlab.example.com'
        "
        autocomplete="off"
        spellcheck="false"
      />
      <template v-if="form.adapter === 'gitlab'">
        <v-textarea
          v-model="form.groups"
          label="Groups, one per line"
          placeholder="team/kits"
          rows="2"
          auto-grow
          spellcheck="false"
        />
        <v-textarea
          v-model="form.projects"
          label="Single projects, one per line"
          placeholder="team/more-kits"
          rows="2"
          auto-grow
          spellcheck="false"
        />
      </template>
      <v-text-field
        v-model="form.ref"
        label="Branch or tag (optional)"
        hint="Without one, the default branch is read."
        persistent-hint
        autocomplete="off"
        spellcheck="false"
      />
    </template>
    <v-text-field
      v-model="form.path"
      label="Folder inside the source (optional)"
      hint="Only kits and prompts below it are read."
      persistent-hint
      autocomplete="off"
      spellcheck="false"
    />

    <template v-if="form.adapter !== 'folder'">
      <v-select
        v-model="form.credential"
        :items="credentials"
        label="Access token"
      />
      <v-text-field
        v-if="form.credential === 'stored'"
        v-model="form.token"
        type="password"
        label="New token"
        hint="A token that can only read is enough. It is stored encrypted and not shown again, but other managers can get it with a runner of their own."
        persistent-hint
        autocomplete="new-password"
      />
      <v-combobox
        v-if="form.credential === 'runner'"
        v-model="form.tokenName"
        :items="offered('credentials')"
        label="Name of the token"
        hint="Its name in the configuration of the runner. The token stays there."
        persistent-hint
      />
    </template>

    <v-select v-model="form.runnerId" :items="runnerChoices" label="Runner" />
    <v-text-field
      v-model.number="form.minutes"
      type="number"
      min="1"
      max="43200"
      label="Read again every … minutes"
    />
  </FormDialog>
</template>
