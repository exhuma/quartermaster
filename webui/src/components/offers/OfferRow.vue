<script setup lang="ts">
// One offered kit: what it is, who offers it and who has it.
import { computed } from 'vue'

import MarkdownView from '@/components/MarkdownView.vue'
import SubscribeButton from '@/components/offers/SubscribeButton.vue'
import { teamKitRoute } from '@/composables/useKits'
import { formatDate, inShort, subscribersText } from '@/format'
import type { Offer } from '@/types/offer'

const props = defineProps<{ offer: Offer }>()
const emit = defineEmits<{
  /** A team of the user gets the kit now; `message` says which. */
  subscribed: [message: string]
}>()

const about = computed(() => {
  const { team, since, subscribers, subscribed_by } = props.offer
  const mine = subscribed_by.map(
    ({ title, version }) => `${title} (${version})`
  )
  const link = mine.length < subscribers ? ', among them' : ':'
  const own = mine.length ? `${link} ${inShort(mine)}` : ''
  return (
    `Offered by ${team.title} since ${formatDate(since)}; ` +
    `${subscribersText(subscribers)}${own}.`
  )
})
</script>

<template>
  <li>
    <router-link
      :to="teamKitRoute(offer.address, { team: offer.team.id })"
      class="text-primary name"
      >{{ offer.address }}</router-link
    >
    <MarkdownView
      :source="offer.description"
      inline
      class="text-medium-emphasis description"
    />
    <span class="about text-medium-emphasis">
      {{ about }}
    </span>
    <div class="action">
      <SubscribeButton
        :offer="offer"
        @subscribed="emit('subscribed', $event)"
      />
    </div>
  </li>
</template>

<style scoped>
li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 18rem) 116px;
  grid-template-areas: 'name about action' 'description about action';
  column-gap: 24px;
  padding: 6px 0;
  border-bottom: 1px solid rgb(var(--v-border-color));
}

.name {
  grid-area: name;
  justify-self: start;
  overflow-wrap: anywhere;
}

.description {
  grid-area: description;
}

.about {
  grid-area: about;
}

.action {
  grid-area: action;
  justify-self: end;
}

@media (max-width: 700px) {
  li {
    grid-template-columns: minmax(0, 1fr) auto;
    grid-template-areas:
      'name action'
      'description description'
      'about about';
  }
}
</style>
