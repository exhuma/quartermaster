<script setup lang="ts">
// The roles of the identity provider that give access to a space. All its
// managers see them, but only those who are admins change them.
import { ref } from 'vue'

import ConfirmDialog from '@/components/ConfirmDialog.vue'
import FormDialog from '@/components/FormDialog.vue'
import ListRow from '@/components/ListRow.vue'
import ListSection from '@/components/ListSection.vue'
import PermissionPicker from '@/components/spaces/PermissionPicker.vue'
import PermissionsDialog from '@/components/spaces/PermissionsDialog.vue'
import { useMe } from '@/composables/useMe'
import { useRowRemoval } from '@/composables/useRowRemoval'
import { useRows } from '@/composables/useRows'
import { useSpace } from '@/composables/useSpace'
import { permissionText, roleText } from '@/spaces'
import type { LinkedRole, Permission, Space } from '@/types/space'

const HEADING = 'space-roles'

const props = defineProps<{ space: Space }>()
const emit = defineEmits<{
  /** The user may have one of the roles themselves. */
  ownPermissions: []
}>()

const { isAdmin } = useMe()
const { getRoles, linkRole, unlinkRole } = useSpace(props.space.slug)
const { rows: roles, loaded, error, refresh } = useRows(getRoles)
const { asking, failed, remove } = useRowRemoval<LinkedRole>(HEADING)

const linking = ref(false)
const role = ref('')
const permissions = ref<Permission[]>([])
const changing = ref<LinkedRole | null>(null)

async function changed(): Promise<void> {
  emit('ownPermissions')
  await refresh()
}

function start(): void {
  role.value = ''
  permissions.value = ['read']
  linking.value = true
}

async function link(): Promise<void> {
  await linkRole(role.value.trim(), permissions.value)
  linking.value = false
  await changed()
}

async function save(chosen: Permission[]): Promise<void> {
  await linkRole(changing.value!.role, chosen)
  changing.value = null
  await changed()
}

function unlink({ role }: LinkedRole): Promise<void> {
  return remove(role, async () => {
    await unlinkRole(role)
    await changed()
  })
}
</script>

<template>
  <ListSection
    :heading-id="HEADING"
    title="Linked roles"
    :count="roles.length"
    :note="`Everybody with such a role in your organization has access without being asked. ${
      isAdmin ? '' : 'Only an admin who manages this space can change them.'
    }`"
  >
    <template #action>
      <v-btn v-if="isAdmin" color="primary" @click="start">Link a role</v-btn>
    </template>

    <ListRow
      v-for="grant in roles"
      :key="grant.role"
      :title="grant.role === '*' ? 'Everybody who can sign in' : grant.role"
      :error="failed.key === grant.role ? failed.text : undefined"
    >
      {{ permissionText(grant.permissions) }}
      <template v-if="isAdmin" #action>
        <v-btn
          :aria-label="`Change what ${roleText(grant.role)} may do`"
          @click="changing = grant"
        >
          Change
        </v-btn>
        <v-btn
          class="text-medium-emphasis font-weight-regular"
          :aria-label="`Unlink ${roleText(grant.role)}`"
          @click="asking = grant"
        >
          Unlink
        </v-btn>
      </template>
    </ListRow>
    <ListRow v-if="loaded && !roles.length" title="No role is linked." />
  </ListSection>
  <v-alert v-if="error" type="error" class="mt-2" :text="error" />

  <FormDialog
    v-if="linking"
    title="Link a role"
    action="Link role"
    :disabled="!role.trim() || !permissions.length"
    :submit="link"
    @close="linking = false"
  >
    <v-text-field
      v-model="role"
      label="Role"
      hint="Exactly as the identity provider sends it. The server cannot check whether it exists."
      persistent-hint
      autocomplete="off"
      autocapitalize="off"
      spellcheck="false"
      autofocus
    />
    <PermissionPicker v-model="permissions" />
    <p>
      Nobody with this role is asked. If it gets the kits, they reach the agents
      of all these people at once.
    </p>
  </FormDialog>
  <PermissionsDialog
    v-if="changing"
    :title="`What ${roleText(changing.role)} may do`"
    :permissions="changing.permissions"
    :save="save"
    @close="changing = null"
  />
  <ConfirmDialog
    :model-value="!!asking"
    :title="asking ? `Unlink ${roleText(asking.role)}?` : ''"
    text="Everybody who is in the space only through this role loses access at once."
    action="Unlink"
    @update:model-value="asking = null"
    @confirm="asking && unlink(asking)"
  />
</template>
