<script setup lang="ts">
// The kits of other teams a team subscribes to.
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import TeamRow from '@/components/teams/TeamRow.vue'
import TeamSection from '@/components/teams/TeamSection.vue'
import { teamKitRoute } from '@/composables/useKits'
import { useRowRemoval } from '@/composables/useRowRemoval'
import { useTeamCatalog } from '@/composables/useTeamCatalog'
import type { Subscription, TeamPage } from '@/types/team'

const HEADING = 'team-subscriptions'

const props = defineProps<{
  page: TeamPage
  /** Whether the user can unsubscribe here. */
  canEdit: boolean
}>()
const emit = defineEmits<{
  /** The team unsubscribed; `message` says from what. */
  changed: [page: TeamPage, message: string]
}>()

const { asking, failed, remove } = useRowRemoval<Subscription>(HEADING)

const nameOf = (address: string) => address.slice(address.indexOf('/') + 1)

function kitRouteOf({ address, team }: Subscription, version?: string) {
  const route = teamKitRoute(address, { team: team.id })
  return version ? { ...route, params: { ...route.params, version } } : route
}

function isMandatoryHere({ address, team }: Subscription): boolean {
  return props.page.agents_get.mandatory.some(
    (kit) =>
      kit.source.team === team.id &&
      nameOf(kit.address) === nameOf(address) &&
      kit.mandatory_by.some((list) => list.team === props.page.id)
  )
}

function consequence(subscription: Subscription): string {
  const lost = `The agents of ${props.page.title} will no longer get it`
  return isMandatoryHere(subscription)
    ? `${lost}, and it is no longer mandatory for them.`
    : `${lost}.`
}

function unsubscribe({ address }: Subscription): Promise<void> {
  return remove(address, async () => {
    const page = await useTeamCatalog(props.page.id).unsubscribe(address)
    emit('changed', page, `${props.page.title} unsubscribed from ${address}.`)
  })
}
</script>

<template>
  <TeamSection
    :heading-id="HEADING"
    title="Kits from other teams"
    :count="page.subscriptions.length"
    :note="`${page.title} subscribes to these. Their teams maintain them.`"
  >
    <template #action>
      <v-btn color="primary" :to="{ name: 'offers' }">See all offers</v-btn>
    </template>

    <TeamRow
      v-for="subscription in page.subscriptions"
      :id="`subscription-${subscription.address}`"
      :key="subscription.address"
      :title="subscription.address"
      :to="subscription.available ? kitRouteOf(subscription) : undefined"
      :description="subscription.description"
      :error="failed.key === subscription.address ? failed.text : undefined"
    >
      <template v-if="!subscription.available">
        <strong>no longer offered by {{ subscription.team.title }}</strong
        >, so agents do not get it
      </template>
      <template v-else>
        {{ subscription.version }}
        <template
          v-if="
            subscription.latest_version &&
            subscription.latest_version !== subscription.version
          "
        >
          ·
          <router-link
            :to="kitRouteOf(subscription, subscription.latest_version)"
            class="text-primary"
            >{{ subscription.latest_version }} is available</router-link
          >
        </template>
      </template>
      <template v-if="canEdit" #action>
        <v-btn
          class="text-medium-emphasis font-weight-regular"
          :aria-label="`Unsubscribe from ${subscription.address}`"
          @click="asking = subscription"
        >
          Unsubscribe
        </v-btn>
      </template>
    </TeamRow>
    <TeamRow v-if="!page.subscriptions.length" title="No subscription yet." />
  </TeamSection>

  <ConfirmDialog
    :model-value="!!asking"
    :title="`Unsubscribe from ${asking?.address}?`"
    :text="asking ? consequence(asking) : ''"
    action="Unsubscribe"
    @update:model-value="asking = null"
    @confirm="asking && unsubscribe(asking)"
  />
</template>
