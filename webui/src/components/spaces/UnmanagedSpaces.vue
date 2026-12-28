<script setup lang="ts">
// The spaces whose managers do not sign in any more, for admins.
import { ref } from 'vue'

import { api } from '@/api'
import FormDialog from '@/components/FormDialog.vue'
import ListRow from '@/components/ListRow.vue'
import ListSection from '@/components/ListSection.vue'
import { useLoading } from '@/composables/useLoading'
import { useRows } from '@/composables/useRows'
import type { SpaceName } from '@/types/space'

const { withLoading } = useLoading()
const {
  rows: spaces,
  loaded,
  error,
  refresh,
} = useRows(() => withLoading(api.get<SpaceName[]>('/api/unmanaged-spaces')))

const appointing = ref<SpaceName | null>(null)
const userId = ref('')

function start(space: SpaceName): void {
  userId.value = ''
  appointing.value = space
}

async function appoint(): Promise<void> {
  const slug = encodeURIComponent(appointing.value!.slug)
  await withLoading(
    api.put(`/api/unmanaged-spaces/${slug}/manager`, {
      user_id: userId.value.trim(),
    })
  )
  appointing.value = null
  await refresh()
}
</script>

<template>
  <div class="pane">
    <h1 class="mb-4">Spaces without a manager</h1>
    <ListSection
      heading-id="unmanaged-spaces"
      title="Nobody looks after them"
      :count="spaces.length"
      note="No manager of these spaces has signed in for a while. You can give them a new one."
    >
      <template #action />
      <ListRow v-for="space in spaces" :key="space.slug" :title="space.name">
        <code>{{ space.slug }}</code>
        <template #action>
          <v-btn
            color="primary"
            :aria-label="`Appoint a manager for ${space.name}`"
            @click="start(space)"
          >
            Appoint
          </v-btn>
        </template>
      </ListRow>
      <ListRow v-if="loaded && !spaces.length" title="Every space has one." />
    </ListSection>
    <v-alert v-if="error" type="error" class="mt-2" :text="error" />

    <FormDialog
      v-if="appointing"
      :title="`New manager for ${appointing.name}`"
      action="Appoint"
      :disabled="!userId.trim()"
      :submit="appoint"
      @close="appointing = null"
    >
      <v-text-field
        v-model="userId"
        label="User id"
        hint="Everybody can copy their own id in the menu with their name."
        persistent-hint
        autocomplete="off"
        autocapitalize="off"
        spellcheck="false"
        autofocus
      />
      <p>
        This person can then change the space and its people. The kits of the
        space do not reach their agents.
      </p>
    </FormDialog>
  </div>
</template>

<style scoped>
.pane {
  max-width: 1100px;
}
</style>
