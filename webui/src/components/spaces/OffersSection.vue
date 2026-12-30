<script setup lang="ts">
// What a space offers to others and who takes it, for its managers. The offer
// itself is made in the files of a source.
import ListRow from '@/components/ListRow.vue'
import ListSection from '@/components/ListSection.vue'
import { getOffers, offerRoute } from '@/composables/useOffers'
import { useRows } from '@/composables/useRows'
import { useSpace } from '@/composables/useSpace'
import type { Space } from '@/types/space'

const props = defineProps<{ space: Space }>()

const { getSubscribers } = useSpace(props.space.slug)
const {
  rows: kits,
  loaded,
  error,
} = useRows(
  async () =>
    (await getOffers()).find(({ space }) => space === props.space.slug)?.kits ??
    []
)
const {
  rows: subscribers,
  loaded: subscribersLoaded,
  error: subscribersError,
} = useRows(getSubscribers)
</script>

<template>
  <ListSection
    heading-id="space-offers"
    title="Offered to other spaces"
    :count="kits.length"
    note="Managers of other spaces can subscribe to these kits. A catalog.toml in a source lists them under offer."
  >
    <ListRow v-if="kits.length" title="Kits">
      <template v-for="(kit, index) in kits" :key="kit.name">
        <template v-if="index">, </template>
        <router-link
          :to="offerRoute({ name: kit.name, space: space.slug })"
          class="text-primary"
          >{{ kit.name }}</router-link
        >
      </template>
    </ListRow>
    <ListRow v-else-if="loaded" title="This space offers no kits." />
    <ListRow
      v-if="subscribersLoaded && (kits.length || subscribers.length)"
      title="Subscribing spaces"
    >
      {{ subscribers.map(({ name }) => name).join(', ') || 'None yet' }}
    </ListRow>
  </ListSection>
  <v-alert
    v-if="error || subscribersError"
    type="error"
    class="mt-2"
    :text="error || subscribersError"
  />
</template>
