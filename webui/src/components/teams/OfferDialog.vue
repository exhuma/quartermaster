<script setup lang="ts">
// Chooses one of a team's kits to offer to the other teams.
import { computed, onMounted, ref } from 'vue'

import { errorMessage } from '@/api'
import { useTeamCatalog } from '@/composables/useTeamCatalog'
import type { TeamKit, TeamPage } from '@/types/team'

const props = defineProps<{ page: TeamPage }>()
const emit = defineEmits<{
  /** The kit is on offer now. */
  offered: [page: TeamPage, kit: string]
  /** The user left without a change. */
  close: []
}>()

const catalog = useTeamCatalog(props.page.id)
const kits = ref<TeamKit[]>([])
const kit = ref<string | null>(null)
const saving = ref(false)
const error = ref('')

const choices = computed(() =>
  kits.value.filter(
    ({ name, broken }) =>
      !broken && !props.page.offers.some((offer) => offer.kit === name)
  )
)

onMounted(async () => {
  try {
    kits.value = await catalog.getOwnKits()
  } catch (err) {
    error.value = errorMessage(err)
  }
})

async function offer(): Promise<void> {
  if (!kit.value) return
  saving.value = true
  error.value = ''
  try {
    emit('offered', await catalog.offer(kit.value), kit.value)
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <v-dialog model-value max-width="560" @update:model-value="emit('close')">
    <v-card title="Offer a kit">
      <v-card-text class="d-flex flex-column ga-4">
        <v-autocomplete
          v-model="kit"
          :items="choices"
          item-title="name"
          item-value="name"
          :item-props="(k: TeamKit) => ({ subtitle: k.description })"
          :filter-keys="['title', 'raw.description']"
          :label="`Kit of ${page.title}`"
          no-data-text="No kit matches, or it is offered already."
          autofocus
        />
        <p>
          Everybody who signs in here can read an offered kit. The agents of
          another team get it only when that team subscribes.
        </p>
        <p v-if="error" class="text-error" role="alert">{{ error }}</p>
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn @click="emit('close')">Cancel</v-btn>
        <v-btn
          color="primary"
          variant="flat"
          :disabled="!kit || saving"
          @click="offer"
        >
          Offer
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
