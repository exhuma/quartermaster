// Authentication state singleton. The server signs the user in and keeps the
// tokens; the browser only has a session cookie that scripts cannot read. So
// "am I signed in?" is a question to the server, asked on every page load.

import { computed, readonly, ref } from 'vue'

import { api, setAuthSuccessHandler, setUnauthorizedHandler } from '@/api'
import {
  authError,
  handleUnauthorized,
  notifyAuthSuccess,
} from '@/auth/reauthGuard'
import { accountError, useMe, type AccountError } from './useMe'

/** What this module uses of `GET /auth/session`. */
interface SessionStatus {
  signed_in: boolean
  /** The server runs without a sign-in: everybody is the same user. */
  fixed_user: boolean
}

const { me, error: meError, fetchMe, clearMe } = useMe()

// False until the first check has ended, so that the sign-in screen does not
// flash for somebody who is signed in.
const checked = ref(false)
const hasSession = ref(false)
const fixedUser = ref(false)
const sessionError = ref<AccountError | null>(null)

/** Ask the server who is signed in. Never throws. */
async function restoreSession(): Promise<void> {
  sessionError.value = null
  try {
    const status = await api.get<SessionStatus>('/auth/session', {
      trackAuth: false,
    })
    fixedUser.value = status.fixed_user
    hasSession.value = status.signed_in
    if (status.signed_in) {
      await fetchMe()
    } else {
      clearMe()
    }
  } catch (err) {
    hasSession.value = false
    clearMe()
    sessionError.value = accountError(err)
  }
  checked.value = true
}

/** Leave for the identity provider, and come back to the current page. */
function signIn(): void {
  const here = window.location.pathname + window.location.search
  window.location.assign(`/auth/login?return_to=${encodeURIComponent(here)}`)
}

/** End the session here and, if it offers that, at the identity provider. */
async function signOut(): Promise<void> {
  let signOutUrl: string | null = null
  try {
    const result = await api.post<{ sign_out_url: string | null }>(
      '/auth/logout',
      undefined,
      { trackAuth: false }
    )
    signOutUrl = result.sign_out_url
  } catch (err) {
    // The session may still be there, so do not pretend that it is not.
    sessionError.value = accountError(err)
    if (sessionError.value) {
      clearMe()
      return
    }
  }
  hasSession.value = false
  clearMe()
  notifyAuthSuccess()
  if (signOutUrl) {
    window.location.assign(signOutUrl)
  }
}

/** Handle the end of a session, and check for one. Called once at boot. */
export function initAuth(): Promise<void> {
  setUnauthorizedHandler(() =>
    handleUnauthorized({ signedIn: () => hasSession.value, signIn })
  )
  setAuthSuccessHandler(notifyAuthSuccess)
  return restoreSession()
}

export function useAuth() {
  return {
    checked: readonly(checked),
    fixedUser: readonly(fixedUser),
    isAuthenticated: computed(() => me.value !== null),
    displayName: computed(() => me.value?.label ?? ''),
    userId: computed(() => me.value?.sub ?? ''),
    /** Refused right after a sign-in, so another one would not help. */
    authError: readonly(authError),
    /** Why the app cannot tell who is signed in. */
    error: computed(() => sessionError.value ?? meError.value),
    restoreSession,
    signIn,
    signOut,
  }
}
