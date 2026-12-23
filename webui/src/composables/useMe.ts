// Current-user rights singleton. Which token claims hold roles, and which
// roles matter, is server configuration, so the SPA fetches /api/me and gates
// editing controls on the result. Both rights fold to false until the first
// successful fetch, so controls stay hidden rather than flashing.

import { computed, ref } from 'vue'

import { api, errorMessage } from '@/api'

export interface Me {
  sub: string
  label: string
  /** May change what is shared with everyone, and manage all app tokens. */
  admin: boolean
  /** May change the catalogs of their own teams. */
  editor: boolean
}

const me = ref<Me | null>(null)
const error = ref<string | null>(null)

export function useMe() {
  const isAdmin = computed(() => me.value?.admin === true)
  const isEditor = computed(() => me.value?.editor === true)

  async function fetchMe(): Promise<void> {
    error.value = null
    try {
      me.value = await api.get<Me>('/api/me')
    } catch (err) {
      // On failure the rights are unknown — fall back to none rather than
      // leaving stale ones that could reveal editing controls.
      me.value = null
      error.value = errorMessage(err)
    }
  }

  return { me, error, isAdmin, isEditor, fetchMe }
}
