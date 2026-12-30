<script setup lang="ts">
// Creates a space, or changes the settings of one.
import { ref, watch } from 'vue'

import FormDialog from '@/components/FormDialog.vue'
import { useSpace } from '@/composables/useSpace'
import { useSpaces } from '@/composables/useSpaces'
import { shortNameOf } from '@/spaces'
import type { Space } from '@/types/space'

const props = defineProps<{
  /** The space to change; none to create one. */
  space?: Space
}>()
const emit = defineEmits<{
  /** The space as it is now. */
  saved: [space: Space]
  close: []
}>()

const { createSpace } = useSpaces()

const name = ref(props.space?.name ?? '')
const slug = ref(props.space?.slug ?? '')
const description = ref(props.space?.description ?? '')
const acceptsShared = ref(props.space?.accepts_shared_runners ?? true)

// The short name follows the name until somebody writes their own.
const ownSlug = ref(false)
watch(name, (text) => {
  if (!props.space && !ownSlug.value) slug.value = shortNameOf(text)
})

async function save(): Promise<void> {
  const fields = {
    name: name.value.trim(),
    description: description.value.trim(),
  }
  emit(
    'saved',
    props.space
      ? await useSpace(props.space.slug).changeSpace({
          ...fields,
          accepts_shared_runners: acceptsShared.value,
        })
      : await createSpace({ ...fields, slug: slug.value.trim() })
  )
}
</script>

<template>
  <FormDialog
    :title="space ? `Settings of ${space.name}` : 'New space'"
    :action="space ? 'Save' : 'Create space'"
    :disabled="!name.trim() || !slug.trim()"
    :submit="save"
    @close="emit('close')"
  >
    <v-text-field v-model="name" label="Name" autofocus />
    <v-text-field
      v-if="!space"
      v-model="slug"
      label="Short name"
      hint="Lower-case letters, digits and hyphens. It is in every address and can never be changed or used again."
      persistent-hint
      autocomplete="off"
      autocapitalize="off"
      spellcheck="false"
      @update:model-value="ownSlug = true"
    />
    <v-textarea
      v-model="description"
      label="Description (optional)"
      hint="Whose kits these are and what they are about. People see it before they accept an invitation."
      persistent-hint
      rows="2"
      auto-grow
    />
    <v-checkbox v-if="space" v-model="acceptsShared">
      <template #label>
        <span>
          Accept shared runners
          <span class="d-block text-medium-emphasis">
            The runners of this server may read the sources. Without them, the
            space needs a runner of its own.
          </span>
        </span>
      </template>
    </v-checkbox>
  </FormDialog>
</template>
