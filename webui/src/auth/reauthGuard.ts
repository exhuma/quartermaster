// Re-authentication loop guard (module-auth-oidc-vue: reauthentication loop
// guard). A 401 normally means that the session has ended, which one trip to
// the identity provider resolves. But the server can refuse a fresh session
// too, for example when it is configured wrongly. Signing in again then changes
// nothing, so an unguarded "401 → sign in" would loop forever. This circuit
// breaker allows one redirect per failure episode and then shows an error.

import { ref } from 'vue'

// Survives the full-page redirect round-trip so we can tell a fresh sign-in
// that still 401s from a first, legitimate expiry.
const ATTEMPT_KEY = 'reauthAttempts'

// Reactive error surfaced by the app shell (App.vue) as a blocking screen.
export const authError = ref<string | null>(null)

// Collapses the burst of parallel 401s a single page load can produce into one
// redirect. Never reset, because the redirect leaves the page.
let redirectInFlight = false

const AUTH_ERROR_MESSAGE =
  'The server refused your session right after you signed in. Signing in ' +
  'again does not help. Contact an administrator if it persists.'

export interface ReauthActions {
  /**
   * Whether the app believed that somebody is signed in. For a signed-out
   * visitor a 401 is an ordinary answer, not the end of a session.
   */
  signedIn: () => boolean
  /** Send the browser to the sign-in, which leaves the page. */
  signIn: () => void
}

// Called on every 401 from the central API seam. First failure → one redirect;
// a second failure trips the breaker and shows the error instead.
export function handleUnauthorized({ signedIn, signIn }: ReauthActions): void {
  if (!signedIn() || redirectInFlight) {
    return
  }
  if (sessionStorage.getItem(ATTEMPT_KEY)) {
    sessionStorage.removeItem(ATTEMPT_KEY)
    authError.value = AUTH_ERROR_MESSAGE
    return
  }
  sessionStorage.setItem(ATTEMPT_KEY, '1')
  redirectInFlight = true
  signIn()
}

// Called on every successful API response, so that a later expiry redirects
// normally.
export function notifyAuthSuccess(): void {
  sessionStorage.removeItem(ATTEMPT_KEY)
  authError.value = null
}
