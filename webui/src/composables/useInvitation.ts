// The invitation somebody has opened.
//
// Its token arrives in the part of the address after `#`, which browsers do
// not send to servers. The sign-in leaves the page and would lose it, so it
// waits in the storage of this tab until the invitation is answered.

import { readonly, ref } from 'vue'

const KEY = 'qm.invitation'

const token = ref(sessionStorage.getItem(KEY))

/** Remember the token of an invitation link. */
export function keepInvitation(value: string): void {
  token.value = value
  sessionStorage.setItem(KEY, value)
}

/** The link that invites somebody. */
export function invitationLink(value: string): string {
  return `${window.location.origin}/invitation#${value}`
}

export function useInvitation() {
  function dropInvitation(): void {
    token.value = null
    sessionStorage.removeItem(KEY)
  }

  return { token: readonly(token), dropInvitation }
}
