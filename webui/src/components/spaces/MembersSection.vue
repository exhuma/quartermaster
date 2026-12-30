<script setup lang="ts">
// The people in a space. Managers change them, and everybody can leave.
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import ConfirmDialog from '@/components/ConfirmDialog.vue'
import ListRow from '@/components/ListRow.vue'
import ListSection from '@/components/ListSection.vue'
import PermissionsDialog from '@/components/spaces/PermissionsDialog.vue'
import { useMe } from '@/composables/useMe'
import { useRowRemoval } from '@/composables/useRowRemoval'
import { useRows } from '@/composables/useRows'
import { useSpace } from '@/composables/useSpace'
import { useSpaces } from '@/composables/useSpaces'
import { formatDate } from '@/format'
import { permissionText } from '@/spaces'
import type { Member, Permission, Space } from '@/types/space'

const HEADING = 'space-members'

const props = defineProps<{ space: Space; manages: boolean }>()
const emit = defineEmits<{
  /** What the user may do here themselves has changed. */
  ownPermissions: []
}>()

const router = useRouter()
const { me } = useMe()
const { fetchSpaces } = useSpaces()
const { getMembers, changeMember, removeMember } = useSpace(props.space.slug)
const { rows: members, loaded, error, refresh } = useRows(getMembers)
const { asking, failed, remove } = useRowRemoval<Member>(HEADING)
const changing = ref<Member | null>(null)

const isMe = (member: Member) => member.user_id === me.value?.sub

/** Only the person themselves can agree to get the kits. */
const mustBeAsked = (member: Member) =>
  !isMe(member) && !member.permissions.includes('read')

function noteFor(member: Member): string | undefined {
  if (isMe(member)) {
    return 'This is you. If you give up managing the space, only another manager can undo it.'
  }
  return mustBeAsked(member)
    ? 'Nobody gets the kits without agreeing. Send an invitation, which adds to what this person may do.'
    : undefined
}

async function save(permissions: Permission[]): Promise<void> {
  const member = changing.value!
  await changeMember(member.user_id, permissions)
  changing.value = null
  if (isMe(member)) emit('ownPermissions')
  await refresh()
}

function leaveOrRemove(member: Member): Promise<void> {
  return remove(member.user_id, async () => {
    await removeMember(member.user_id)
    if (!isMe(member)) return refresh()
    await fetchSpaces()
    // A linked role can still let them in.
    await router.push({ name: 'spaces' })
  })
}
</script>

<template>
  <ListSection
    :heading-id="HEADING"
    title="Members"
    :count="members.length"
    note="They accepted an invitation. Everybody in the space sees them."
  >
    <template #action />

    <ListRow
      v-for="member in members"
      :key="member.user_id"
      :title="`${member.display_name}${isMe(member) ? ' (you)' : ''}`"
      :error="failed.key === member.user_id ? failed.text : undefined"
    >
      {{ permissionText(member.permissions) }} · since
      {{ formatDate(member.joined_at) }}
      <template #action>
        <v-btn
          v-if="manages"
          :aria-label="`Change what ${member.display_name} may do`"
          @click="changing = member"
        >
          Change
        </v-btn>
        <v-btn
          v-if="manages || isMe(member)"
          class="text-medium-emphasis font-weight-regular"
          :aria-label="
            isMe(member) ? 'Leave the space' : `Remove ${member.display_name}`
          "
          @click="asking = member"
        >
          {{ isMe(member) ? 'Leave' : 'Remove' }}
        </v-btn>
      </template>
    </ListRow>
    <ListRow v-if="loaded && !members.length" title="Nobody is a member.">
      People are here through a linked role only.
    </ListRow>
  </ListSection>
  <v-alert v-if="error" type="error" class="mt-2" :text="error" />

  <PermissionsDialog
    v-if="changing"
    :title="`What ${changing.display_name} may do`"
    :permissions="changing.permissions"
    :without-kits="mustBeAsked(changing)"
    :note="noteFor(changing)"
    :save="save"
    @close="changing = null"
  />
  <ConfirmDialog
    :model-value="!!asking"
    :title="
      asking && isMe(asking)
        ? `Leave ${space.name}?`
        : `Remove ${asking?.display_name}?`
    "
    :text="
      asking && isMe(asking)
        ? 'Your agents no longer get its kits, unless a linked role gives you access. To come back, you need a new invitation.'
        : 'Their agents no longer get the kits, unless a linked role gives them access. Invitations they created stop working.'
    "
    :action="asking && isMe(asking) ? 'Leave' : 'Remove'"
    @update:model-value="asking = null"
    @confirm="asking && leaveOrRemove(asking)"
  />
</template>
