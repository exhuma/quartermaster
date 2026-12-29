<script setup lang="ts">
// Why the user has no kits or prompts, and what to do.
import { computed } from 'vue'

import { useMe } from '@/composables/useMe'
import { useSpaces } from '@/composables/useSpaces'

defineProps<{
  /** What is missing, in the plural: "kits". */
  noun: string
}>()

const { me } = useMe()
const { spaces } = useSpaces()

const managed = computed(() =>
  spaces.value.filter(({ permissions }) => permissions.includes('manage'))
)
const mayCreate = computed(() => !!me.value?.may_create_spaces)
</script>

<template>
  <div class="empty">
    <template v-if="spaces.length">
      <h1>No {{ noun }} yet</h1>
      <p>
        Your agents get the {{ noun }} of your spaces, and there are none in
        them yet.
        {{
          managed.length
            ? `Add a source with some to a space that you manage${
                noun === 'kits'
                  ? ', or subscribe it to kits of another space'
                  : ''
              }:`
            : 'Whoever manages a space of yours can add a source with some.'
        }}
      </p>
      <ul v-if="managed.length">
        <li v-for="space in managed" :key="space.slug">
          <router-link
            :to="{ name: 'space', params: { slug: space.slug } }"
            class="text-primary"
            >{{ space.name }}</router-link
          >
          <template v-if="!space.permissions.includes('read')">
            (its {{ noun }} do not reach your agents)</template
          >
        </li>
      </ul>
    </template>
    <template v-else>
      <h1>You are in no space yet</h1>
      <p>
        {{ noun === 'kits' ? 'Kits' : 'Prompts' }} come from spaces. A space is
        a group of people who share kits and prompts, and your agents get what
        your spaces have.
      </p>
      <p>
        {{
          mayCreate
            ? 'Create a space of your own and add a source with kits to it, such as a git repository. Or ask somebody who manages a space for an invitation.'
            : 'Ask somebody who manages a space for an invitation.'
        }}
      </p>
      <v-btn
        v-if="mayCreate"
        :to="{ name: 'spaces' }"
        color="primary"
        variant="flat"
      >
        Go to the spaces
      </v-btn>
    </template>
  </div>
</template>

<style scoped>
.empty {
  max-width: 640px;
  padding: 24px 20px 40px;
}

p,
ul {
  margin: 12px 0;
}

ul {
  padding-left: 20px;
}
</style>
