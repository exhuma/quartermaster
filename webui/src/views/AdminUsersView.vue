<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { errorMessage } from '@/api'
import AllAppTokens from '@/components/AllAppTokens.vue'
import ShortId from '@/components/ShortId.vue'
import { useRoles } from '@/composables/useRoles'

const { roles, error, fetchRoles, setRole, removeRole } = useRoles()

const adding = ref(false)
const newId = ref('')
const newLabel = ref('')
const actionError = ref('')

onMounted(fetchRoles)

async function attempt(work: Promise<void>): Promise<boolean> {
  actionError.value = ''
  try {
    await work
    return true
  } catch (err) {
    actionError.value = errorMessage(err)
    return false
  }
}

async function add(): Promise<void> {
  if (await attempt(setRole(newId.value, 'editor', newLabel.value))) {
    adding.value = false
    newId.value = newLabel.value = ''
  }
}
</script>

<template>
  <div class="page">
    <header class="d-flex align-center ga-3">
      <h1>Users</h1>
      <v-spacer />
      <v-btn color="primary" variant="flat" @click="adding = true">
        Add editor
      </v-btn>
    </header>
    <p class="mb-4 text-medium-emphasis">
      Editors can change the shared kits and prompts. Everyone else can read
      them.
    </p>

    <v-alert
      v-if="error || (actionError && !adding)"
      type="error"
      class="mb-4"
      :text="error || actionError"
    />

    <v-table>
      <thead>
        <tr>
          <th>User</th>
          <th>Id</th>
          <th>Role</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="user in roles" :key="user.sub">
          <td>{{ user.label || 'No name' }}</td>
          <td><ShortId :id="user.sub" /></td>
          <td>{{ user.role === 'editor' ? 'Editor' : 'Reader' }}</td>
          <td class="text-right">
            <span
              v-if="user.source === 'bootstrap'"
              class="text-medium-emphasis"
            >
              set in the server configuration
            </span>
            <v-btn
              v-else-if="user.role === 'editor'"
              @click="attempt(removeRole(user.sub))"
            >
              Make reader
            </v-btn>
            <v-btn
              v-else
              @click="attempt(setRole(user.sub, 'editor', user.label))"
            >
              Make editor
            </v-btn>
          </td>
        </tr>
      </tbody>
    </v-table>

    <AllAppTokens class="mt-8" />

    <v-dialog v-model="adding" max-width="480">
      <v-card title="Add editor">
        <v-card-text class="d-flex flex-column ga-4">
          <v-alert v-if="actionError" type="error" :text="actionError" />
          <v-text-field
            v-model="newId"
            label="User id"
            hint="Their id at the identity provider. They find it as “sub” at /api/me."
            persistent-hint
            autofocus
          />
          <v-text-field v-model="newLabel" label="Name (optional)" />
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn @click="adding = false">Cancel</v-btn>
          <v-btn color="primary" variant="flat" :disabled="!newId" @click="add">
            Add
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>
