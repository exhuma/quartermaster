<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import RunnersSection from '@/components/spaces/RunnersSection.vue'
import SpaceDialog from '@/components/spaces/SpaceDialog.vue'
import SpaceList from '@/components/spaces/SpaceList.vue'
import SpacePane from '@/components/spaces/SpacePane.vue'
import UnmanagedSpaces from '@/components/spaces/UnmanagedSpaces.vue'
import SplitView from '@/components/SplitView.vue'
import { useMe } from '@/composables/useMe'
import { useSpaces } from '@/composables/useSpaces'
import type { Space } from '@/types/space'

const route = useRoute()
const router = useRouter()
const { me, isAdmin } = useMe()
const { spaces, loaded, error, fetchSpaces } = useSpaces()

const slug = computed(() => String(route.params.slug ?? ''))
const creating = ref(false)

function created(space: Space): void {
  creating.value = false
  void router.push({ name: 'space', params: { slug: space.slug } })
}

onMounted(fetchSpaces)
</script>

<template>
  <SplitView :open="route.name !== 'spaces'" :back="{ name: 'spaces' }">
    <template #list>
      <SpaceList
        :spaces="spaces"
        :loaded="loaded"
        :may-create="!!me?.may_create_spaces"
        :admin="isAdmin"
        @create="creating = true"
      />
    </template>

    <v-alert v-if="error" type="error" class="mb-4" :text="error" />
    <UnmanagedSpaces v-if="route.name === 'unmanaged-spaces'" />
    <div v-else-if="route.name === 'shared-runners'" class="runners">
      <h1 class="mb-4">Shared runners</h1>
      <RunnersSection
        :space="null"
        note="They read the sources of every space that accepts shared runners."
      />
    </div>
    <SpacePane v-else-if="slug" :key="slug" :slug="slug" />
    <p v-else class="intro text-medium-emphasis">
      A space is a group of people who share kits and prompts. They come from
      git repositories, GitLab projects or folders. You get into a space by an
      invitation, or by a role that your organization gave you.
    </p>
  </SplitView>
  <SpaceDialog v-if="creating" @saved="created" @close="creating = false" />
</template>

<style scoped>
.runners {
  max-width: 1100px;
}

.intro {
  max-width: 640px;
}
</style>
