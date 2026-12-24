<script setup lang="ts">
// What a team offers to the others, and which teams took it.
import { ref } from 'vue'

import ConfirmDialog from '@/components/ConfirmDialog.vue'
import OfferDialog from '@/components/teams/OfferDialog.vue'
import TeamChips from '@/components/teams/TeamChips.vue'
import TeamRow from '@/components/teams/TeamRow.vue'
import TeamSection from '@/components/teams/TeamSection.vue'
import { teamKitRoute } from '@/composables/useKits'
import { focusOn, useRowRemoval } from '@/composables/useRowRemoval'
import { useTeamCatalog } from '@/composables/useTeamCatalog'
import { formatDate, inShort } from '@/format'
import type { TeamOffer, TeamPage } from '@/types/team'

const HEADING = 'team-offers'

const props = defineProps<{
  page: TeamPage
  /** Whether the user can change what is offered here. */
  canEdit: boolean
}>()
const emit = defineEmits<{
  /** An offer was made or withdrawn; `message` says so. */
  changed: [page: TeamPage, message: string]
}>()

const adding = ref(false)
const { asking, failed, remove } = useRowRemoval<TeamOffer>(HEADING)

const rowId = (kit: string) => `offer-${kit}`

function consequence({ subscribers }: TeamOffer): string {
  if (!subscribers.length) return 'No team subscribes to it.'
  const teams = inShort(subscribers.map((team) => team.title))
  return `The agents of ${teams} will no longer get it.`
}

async function offered(page: TeamPage, kit: string): Promise<void> {
  adding.value = false
  emit('changed', page, `${kit} is offered to the other teams.`)
  await focusOn(rowId(kit))
}

async function close(): Promise<void> {
  adding.value = false
  await focusOn('offer-a-kit')
}

function withdraw({ kit }: TeamOffer): Promise<void> {
  return remove(kit, async () => {
    const page = await useTeamCatalog(props.page.id).withdraw(kit)
    emit('changed', page, `${kit} is no longer offered.`)
  })
}
</script>

<template>
  <TeamSection
    :heading-id="HEADING"
    :title="`Kits ${page.title} offers`"
    :count="page.offers.length"
    note="Other teams get them only when they subscribe, and cannot change them."
  >
    <template #action>
      <v-btn
        v-if="canEdit"
        id="offer-a-kit"
        color="primary"
        @click="adding = true"
      >
        Offer a kit
      </v-btn>
    </template>

    <TeamRow
      v-for="offer in page.offers"
      :id="rowId(offer.kit)"
      :key="offer.kit"
      :title="offer.kit"
      :to="
        offer.missing ? undefined : teamKitRoute(offer.kit, { team: page.id })
      "
      :description="offer.description"
      :error="failed.key === offer.kit ? failed.text : undefined"
    >
      <template v-if="offer.missing">
        <strong>no longer available</strong>, so no team gets it
      </template>
      <div v-else class="d-flex flex-wrap align-center gc-2">
        since {{ formatDate(offer.since) }} ·
        <TeamChips v-if="offer.subscribers.length" :teams="offer.subscribers" />
        <template v-else>no team subscribes yet</template>
      </div>
      <template v-if="canEdit" #action>
        <v-btn
          class="text-medium-emphasis font-weight-regular"
          :aria-label="`Withdraw ${offer.kit}`"
          @click="asking = offer"
        >
          Withdraw
        </v-btn>
      </template>
    </TeamRow>
    <TeamRow v-if="!page.offers.length" title="No kit is offered yet." />
  </TeamSection>

  <OfferDialog v-if="adding" :page="page" @offered="offered" @close="close" />
  <ConfirmDialog
    :model-value="!!asking"
    :title="`Stop offering ${asking?.kit}?`"
    :text="asking ? consequence(asking) : ''"
    action="Stop offering"
    @update:model-value="asking = null"
    @confirm="asking && withdraw(asking)"
  />
</template>
