<script setup lang="ts">
// Asks for which team to subscribe to an offered kit, and says what it means.
import { computed, ref } from 'vue'

import { errorMessage } from '@/api'
import CodeSnippet from '@/components/CodeSnippet.vue'
import { versionOf } from '@/composables/useOffers'
import { useTeamCatalog } from '@/composables/useTeamCatalog'
import { repositoryName } from '@/format'
import type { Offer } from '@/types/offer'
import type { OwnTeam } from '@/types/team'

const props = defineProps<{
  offer: Offer
  /** The teams to choose from, at least one. */
  teams: OwnTeam[]
}>()
const emit = defineEmits<{
  /** The team gets the kit now; `message` says so. */
  subscribed: [message: string]
  /** The user left without a change. */
  close: []
}>()

const id = ref(props.teams[0].id)
const saving = ref(false)
const error = ref('')

const team = computed(
  () => props.teams.find((t) => t.id === id.value) ?? props.teams[0]
)
const followed = computed(() => versionOf(props.offer, team.value.id))
const action = computed(() =>
  followed.value ? `Switch to ${props.offer.latest_version}` : 'Subscribe'
)
const rule = computed(
  () => `"${props.offer.address}" = "${props.offer.latest_version}"`
)

async function subscribe(): Promise<void> {
  const { address, latest_version: version } = props.offer
  saving.value = true
  error.value = ''
  try {
    await useTeamCatalog(team.value.id).subscribe(address, version)
    emit('subscribed', `${team.value.title} gets ${address} ${version} now.`)
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <v-dialog model-value max-width="560" @update:model-value="emit('close')">
    <v-card :title="`${action}: ${offer.address}`">
      <v-card-text class="d-flex flex-column ga-4">
        <v-select
          v-if="teams.length > 1"
          v-model="id"
          :items="teams"
          item-title="title"
          item-value="id"
          label="Team"
        />
        <p>
          All agents of {{ team.title }} get version
          {{ offer.latest_version }} of this kit when it matches their
          task<template v-if="followed">, instead of {{ followed }}</template
          >.
        </p>
        <p>
          {{ offer.team.title }} can still improve this version. A newer major
          version waits until you switch to it.
        </p>
        <div v-if="!team.editable_here">
          {{ team.title }} is managed in git.
          {{ followed ? 'Change this line' : 'Add this line' }} under
          <code>[subscribe]</code> in <code>catalog.toml</code> of
          <a
            v-if="team.git?.source_url"
            :href="team.git.source_url"
            target="_blank"
            rel="noopener"
            class="text-primary"
            >{{ repositoryName(team.git.source_url) }}</a
          ><template v-else>its git repository</template>:
          <CodeSnippet :code="rule" />
        </div>
        <p v-if="error" class="text-error" role="alert">{{ error }}</p>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn @click="emit('close')">
          {{ team.editable_here ? 'Cancel' : 'Close' }}
        </v-btn>
        <v-btn
          v-if="team.editable_here"
          color="primary"
          variant="flat"
          :disabled="saving"
          @click="subscribe"
        >
          {{ action }}
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
