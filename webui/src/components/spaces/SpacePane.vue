<script setup lang="ts">
// One space: what the user has there, its people and, for managers, everything
// that can be changed.
import { computed, onMounted, ref, useTemplateRef } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError, errorMessage } from '@/api'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import InvitationsSection from '@/components/spaces/InvitationsSection.vue'
import MembersSection from '@/components/spaces/MembersSection.vue'
import OffersSection from '@/components/spaces/OffersSection.vue'
import RolesSection from '@/components/spaces/RolesSection.vue'
import RunnersSection from '@/components/spaces/RunnersSection.vue'
import SourcesSection from '@/components/spaces/SourcesSection.vue'
import SpaceContent from '@/components/spaces/SpaceContent.vue'
import SpaceDialog from '@/components/spaces/SpaceDialog.vue'
import SubscriptionsSection from '@/components/spaces/SubscriptionsSection.vue'
import { useSpace } from '@/composables/useSpace'
import { useSpaces } from '@/composables/useSpaces'
import type { Space } from '@/types/space'

const props = defineProps<{ slug: string }>()

const router = useRouter()
const { fetchSpaces } = useSpaces()
const { getSpace, deleteSpace } = useSpace(props.slug)

const space = ref<Space | null>(null)
const error = ref('')
const editing = ref(false)
const deleting = ref(false)
const content = useTemplateRef('content')
const offers = ref(0)

const reads = computed(() => !!space.value?.permissions.includes('read'))
const manages = computed(() => !!space.value?.permissions.includes('manage'))
const own = computed(() => {
  if (!reads.value) {
    return 'You manage this space. Its kits and prompts do not reach your agents, and are not shown to you.'
  }
  return `Your agents get the kits and prompts of this space.${
    manages.value ? ' You also manage it.' : ''
  }`
})

async function load(): Promise<void> {
  error.value = ''
  try {
    space.value = await getSpace()
  } catch (err) {
    space.value = null
    error.value =
      err instanceof ApiError && err.status === 404
        ? 'There is no such space, or you are not in it. A manager of the space can invite you.'
        : errorMessage(err)
  }
}
onMounted(load)

async function saved(changed: Space): Promise<void> {
  space.value = changed
  editing.value = false
  await fetchSpaces()
}

/** Look again what the user may do, here and in the list. */
async function reload(): Promise<void> {
  await Promise.all([load(), fetchSpaces()])
}

/** A sync changes the kits of the space, and what it offers. */
function synced(): void {
  offers.value++
  void content.value?.reload()
}

async function remove(): Promise<void> {
  error.value = ''
  try {
    await deleteSpace()
  } catch (err) {
    error.value = errorMessage(err)
    return
  }
  await fetchSpaces()
  await router.push({ name: 'spaces' })
}
</script>

<template>
  <v-alert v-if="error" type="error" class="mb-4" :text="error" />

  <div v-if="space" class="pane">
    <div class="d-flex align-center flex-wrap gc-2">
      <h1>{{ space.name }}</h1>
      <v-spacer />
      <template v-if="manages">
        <v-btn color="primary" @click="editing = true">Settings</v-btn>
        <v-btn color="error" @click="deleting = true">Delete</v-btn>
      </template>
    </div>
    <p v-if="space.description" class="description">{{ space.description }}</p>
    <p class="text-medium-emphasis">
      {{ own }} Short name: <code>{{ space.slug }}</code>
    </p>

    <div v-if="reads" class="mt-6">
      <SpaceContent ref="content" :space="space.slug" />
    </div>
    <div class="mt-6">
      <SubscriptionsSection :space="space" :manages="manages" />
    </div>
    <div v-if="manages" class="mt-8">
      <SourcesSection :space="space" @changed="synced" />
    </div>
    <div v-if="manages" class="mt-8">
      <OffersSection :key="offers" :space="space" />
    </div>
    <div class="mt-8">
      <MembersSection
        :space="space"
        :manages="manages"
        @own-permissions="reload"
      />
    </div>
    <template v-if="manages">
      <div class="mt-8"><InvitationsSection :space="space" /></div>
      <div class="mt-8">
        <RolesSection :space="space" @own-permissions="reload" />
      </div>
      <div class="mt-8">
        <!-- Changing the settings changes which runners there are. -->
        <RunnersSection
          :key="String(space.accepts_shared_runners)"
          :space="space.slug"
          :note="`They read the sources. This space ${
            space.accepts_shared_runners ? 'accepts' : 'does not accept'
          } shared runners, which you can change in its settings.`"
        />
      </div>
    </template>

    <SpaceDialog
      v-if="editing"
      :space="space"
      @saved="saved"
      @close="editing = false"
    />
    <ConfirmDialog
      v-model="deleting"
      :title="`Delete ${space.name}?`"
      text="Everybody in it loses the kits and prompts at once, and so does every space that subscribes to it. The sources and their files are deleted here, but not where they come from. The short name cannot be used again."
      action="Delete space"
      @confirm="remove"
    />
  </div>
</template>

<style scoped>
.pane {
  max-width: 1100px;
}

.description {
  white-space: pre-line;
}
</style>
