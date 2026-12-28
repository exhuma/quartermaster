<script setup lang="ts">
// The open invitations of a space, for its managers.
import { ref } from 'vue'

import CodeSnippet from '@/components/CodeSnippet.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import FormDialog from '@/components/FormDialog.vue'
import ListRow from '@/components/ListRow.vue'
import ListSection from '@/components/ListSection.vue'
import PermissionPicker from '@/components/spaces/PermissionPicker.vue'
import { invitationLink } from '@/composables/useInvitation'
import { useRowRemoval } from '@/composables/useRowRemoval'
import { useRows } from '@/composables/useRows'
import { useSpace } from '@/composables/useSpace'
import { formatDate } from '@/format'
import { permissionText } from '@/spaces'
import type {
  Invitation,
  NewInvitation,
  Permission,
  Space,
} from '@/types/space'

const HEADING = 'space-invitations'

const props = defineProps<{ space: Space }>()

const { getInvitations, invite, withdraw } = useSpace(props.space.slug)
const { rows: invitations, loaded, error, refresh } = useRows(getInvitations)
const { asking, failed, remove } = useRowRemoval<Invitation>(HEADING)

const inviting = ref(false)
const permissions = ref<Permission[]>([])
const note = ref('')
const created = ref<NewInvitation | null>(null)

function start(): void {
  permissions.value = ['read']
  note.value = ''
  inviting.value = true
}

async function create(): Promise<void> {
  created.value = await invite(permissions.value, note.value.trim())
  inviting.value = false
  await refresh()
}

function onWithdraw({ id }: Invitation): Promise<void> {
  return remove(id, async () => {
    await withdraw(id)
    if (created.value?.id === id) created.value = null
    await refresh()
  })
}
</script>

<template>
  <ListSection
    :heading-id="HEADING"
    title="Open invitations"
    :count="invitations.length"
    note="Each link lets one person in, who sees what it means before accepting."
  >
    <template #action>
      <v-btn color="primary" @click="start">Invite somebody</v-btn>
    </template>

    <ListRow
      v-for="invitation in invitations"
      :key="invitation.id"
      :title="invitation.note || 'Without a note'"
      :error="failed.key === invitation.id ? failed.text : undefined"
    >
      {{ permissionText(invitation.permissions) }} · until
      {{ formatDate(invitation.expires_at) }}
      <template #action>
        <v-btn
          class="text-medium-emphasis font-weight-regular"
          :aria-label="`Withdraw the invitation ${invitation.note}`"
          @click="asking = invitation"
        >
          Withdraw
        </v-btn>
      </template>
    </ListRow>
    <ListRow v-if="loaded && !invitations.length" title="No open invitation." />
  </ListSection>
  <v-alert v-if="error" type="error" class="mt-2" :text="error" />
  <div v-if="created" class="mt-4" role="status">
    <strong>Send this link to one person now. It won't be shown again.</strong>
    <CodeSnippet :code="invitationLink(created.token)" />
  </div>

  <FormDialog
    v-if="inviting"
    title="Invite somebody"
    action="Create link"
    :disabled="!permissions.length"
    :submit="create"
    @close="inviting = false"
  >
    <PermissionPicker v-model="permissions" />
    <v-text-field
      v-model="note"
      label="Note (optional)"
      hint="Only managers see it, for example the name of the person."
      persistent-hint
      autocomplete="off"
    />
  </FormDialog>
  <ConfirmDialog
    :model-value="!!asking"
    title="Withdraw this invitation?"
    text="Its link stops working at once."
    action="Withdraw"
    @update:model-value="asking = null"
    @confirm="asking && onWithdraw(asking)"
  />
</template>
