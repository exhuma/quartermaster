<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { useRoles } from '@/composables/useRoles'
import type { RoleRow } from '@/composables/useRoles'
import AllAppTokensCard from '@/components/AllAppTokensCard.vue'
import SectionHeader from '@/components/SectionHeader.vue'

const { roles, error, fetchRoles, setRole, removeRole } = useRoles()

const headers = [
  { title: 'Subject', key: 'sub' },
  { title: 'Label', key: 'label' },
  { title: 'Role', key: 'role' },
  { title: 'Source', key: 'source' },
  { title: '', key: 'actions', sortable: false, align: 'end' as const },
]

const grantOpen = ref(false)
const newSub = ref('')
const newLabel = ref('')
const actionError = ref<string | null>(null)

onMounted(fetchRoles)

async function grantEditor(): Promise<void> {
  actionError.value = null
  try {
    await setRole(newSub.value, 'editor', newLabel.value)
    grantOpen.value = false
    newSub.value = ''
    newLabel.value = ''
  } catch (err) {
    actionError.value = err instanceof Error ? err.message : String(err)
  }
}

async function demote(row: RoleRow): Promise<void> {
  actionError.value = null
  try {
    // Reverting to the default role removes the stored record.
    await removeRole(row.sub)
  } catch (err) {
    actionError.value = err instanceof Error ? err.message : String(err)
  }
}

async function promote(row: RoleRow): Promise<void> {
  actionError.value = null
  try {
    await setRole(row.sub, 'editor', row.label)
  } catch (err) {
    actionError.value = err instanceof Error ? err.message : String(err)
  }
}
</script>

<template>
  <v-container>
    <SectionHeader
      title="Users &amp; roles"
      subtitle="Editors can modify the shared kit catalog and manage roles. Everyone else is a read-only consumer. Bootstrap editors (from QM_INITIAL_EDITORS) cannot be revoked here."
      tag="ACCESS_CONTROL"
    />
    <div class="d-flex align-center mb-4">
      <v-spacer />
      <v-btn
        color="primary"
        prepend-icon="mdi-account-plus"
        @click="grantOpen = true"
      >
        Grant editor
      </v-btn>
    </div>

    <v-alert
      v-if="error || actionError"
      type="error"
      variant="tonal"
      class="mb-4"
      :text="error || actionError || ''"
    />

    <v-card>
      <v-data-table :headers="headers" :items="roles" item-value="sub">
        <template #item.role="{ item }">
          <v-chip
            size="small"
            :color="item.role === 'editor' ? 'primary' : undefined"
            variant="tonal"
          >
            {{ item.role }}
          </v-chip>
        </template>
        <template #item.source="{ item }">
          <v-chip
            v-if="item.source === 'bootstrap'"
            size="small"
            variant="tonal"
            color="warning"
          >
            bootstrap
          </v-chip>
          <span v-else class="text-medium-emphasis">store</span>
        </template>
        <template #item.actions="{ item }">
          <v-btn
            v-if="item.source === 'bootstrap'"
            size="small"
            variant="text"
            disabled
          >
            locked
          </v-btn>
          <v-btn
            v-else-if="item.role === 'editor'"
            size="small"
            variant="text"
            color="error"
            @click="demote(item)"
          >
            Revoke editor
          </v-btn>
          <v-btn
            v-else
            size="small"
            variant="text"
            color="primary"
            @click="promote(item)"
          >
            Make editor
          </v-btn>
        </template>
      </v-data-table>
    </v-card>

    <AllAppTokensCard />

    <v-dialog v-model="grantOpen" max-width="520">
      <v-card title="Grant editor role">
        <v-card-text>
          <v-text-field
            v-model="newSub"
            label="User id"
            placeholder="the user's stable id"
          />
          <v-text-field v-model="newLabel" label="Label (optional)" />
          <p class="text-caption text-medium-emphasis">
            The stable id from the identity provider, shown as
            <code>sub</code> by the user's /api/me endpoint.
          </p>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" @click="grantOpen = false">Cancel</v-btn>
          <v-btn color="primary" @click="grantEditor">Grant</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </v-container>
</template>
