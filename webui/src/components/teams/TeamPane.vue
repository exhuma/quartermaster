<script setup lang="ts">
// One team, or the company-wide catalog: what its agents get, which
// kits of other teams it subscribes to and what it offers.
import { computed, onMounted, ref } from 'vue'

import { errorMessage } from '@/api'
import MandatoryKits from '@/components/teams/MandatoryKits.vue'
import TeamOffers from '@/components/teams/TeamOffers.vue'
import TeamSubscriptions from '@/components/teams/TeamSubscriptions.vue'
import { useTeamCatalog } from '@/composables/useTeamCatalog'
import { repositoryName } from '@/format'
import type { TeamPage } from '@/types/team'

const props = defineProps<{
  /** The team; null for the company-wide catalog. */
  id: string | null
}>()

const page = ref<TeamPage | null>(null)
const error = ref('')
/** What the last change did, for screen readers. */
const message = ref('')

const canEdit = computed(
  () => !!page.value?.may_edit && page.value.editable_here
)
const git = computed(() => page.value?.git)
const repository = computed(() => repositoryName(git.value?.source_url))
const problems = computed(() =>
  page.value && (page.value.may_edit || git.value) ? page.value.problems : []
)

onMounted(async () => {
  try {
    page.value = await useTeamCatalog(props.id).getPage()
  } catch (err) {
    error.value = errorMessage(err)
  }
})

function changed(fresh: TeamPage, text: string): void {
  page.value = fresh
  message.value = text
}
</script>

<template>
  <v-alert v-if="error" type="error" :text="error" />

  <div v-if="page" class="pane">
    <h1>{{ page.title }}</h1>
    <p v-if="git">
      This {{ id === null ? 'catalog' : 'team' }} is managed in git. To change
      it, edit <code>{{ git.rules_file }}</code> in
      <a
        v-if="git.source_url"
        :href="git.source_url"
        target="_blank"
        rel="noopener"
        class="text-primary"
        >{{ repository }}</a
      ><template v-else>its git repository</template>.
    </p>
    <p v-else-if="!page.may_edit" class="text-medium-emphasis">
      Only {{ id === null ? 'admins' : 'editors of this team' }} can change
      this.
    </p>
    <details v-if="problems.length">
      <summary>
        <v-icon icon="mdi-alert" size="small" color="warning" />
        {{
          problems.length === 1
            ? 'One part of catalog.toml has no effect'
            : `${problems.length} parts of catalog.toml have no effect`
        }}
      </summary>
      <ul>
        <li v-for="problem in problems" :key="problem">{{ problem }}</li>
      </ul>
    </details>

    <div class="mt-4">
      <MandatoryKits :page="page" :can-edit="canEdit" @changed="changed" />
    </div>
    <template v-if="id !== null">
      <div class="mt-8">
        <TeamSubscriptions
          :page="page"
          :can-edit="canEdit"
          @changed="changed"
        />
      </div>
      <div class="mt-8">
        <TeamOffers :page="page" :can-edit="canEdit" @changed="changed" />
      </div>
    </template>
    <p class="d-sr-only" role="status">{{ message }}</p>
  </div>
</template>

<style scoped>
.pane {
  max-width: 1100px;
}

details {
  margin-top: 8px;
}

summary {
  cursor: pointer;
}

details ul {
  margin: 4px 0 0;
  padding-left: 24px;
}
</style>
