// Current-user rights singleton. Which token claims hold roles, and which
// roles matter, is server configuration, so the SPA fetches /api/me and gates
// editing controls on the result. Without a successful fetch nobody is an
// admin, so controls stay hidden rather than flashing.

import { computed, ref } from 'vue'

import { api, ApiError, errorMessage } from '@/api'

export interface Me {
  sub: string
  label: string
  /** May change what is shared with everyone, and manage all app tokens. */
  admin: boolean
  /** May change the catalogs of their own teams. */
  editor: boolean
  may_create_spaces: boolean
}

/** Why the app cannot tell who the user is. */
export interface AccountError {
  kind: 'forbidden' | 'unavailable' | 'unknown'
  text: string
}

const me = ref<Me | null>(null)
const error = ref<AccountError | null>(null)

/** Say what went wrong; null for a 401, which only means "signed out". */
export function accountError(err: unknown): AccountError | null {
  const status = err instanceof ApiError ? err.status : 0
  if (status === 401) return null
  const kinds = { 403: 'forbidden', 503: 'unavailable' } as const
  const kind = kinds[status as keyof typeof kinds] ?? 'unknown'
  return { kind, text: errorMessage(err) }
}

export function useMe() {
  const isAdmin = computed(() => me.value?.admin === true)

  async function fetchMe(): Promise<void> {
    error.value = null
    try {
      me.value = await api.get<Me>('/api/me')
    } catch (err) {
      // On failure the rights are unknown — fall back to none rather than
      // leaving stale ones that could reveal editing controls.
      me.value = null
      error.value = accountError(err)
    }
  }

  function clearMe(): void {
    me.value = null
    error.value = null
  }

  return { me, error, isAdmin, fetchMe, clearMe }
}
