// App tokens for agents: the user's own or, for admins, those of everybody.
// The server shows the text of a token only once, in the answer to `mint`.

import { ref } from 'vue'

import { api } from '@/api'
import type { AppToken, MintedToken } from '@/types/kit'
import { useLoading } from './useLoading'

const { withLoading } = useLoading()

export function useAppTokens({ everyone = false } = {}) {
  const tokens = ref<AppToken[]>([])

  async function fetchTokens(): Promise<void> {
    const answer = await withLoading(
      api.get<{ tokens: AppToken[] }>(
        everyone ? '/auth/tokens?everyone=true' : '/auth/tokens'
      )
    )
    tokens.value = answer.tokens
  }

  async function mint(name: string): Promise<MintedToken> {
    const minted = await withLoading(
      api.post<MintedToken>('/auth/tokens', { name })
    )
    await fetchTokens()
    return minted
  }

  async function revoke(id: string): Promise<void> {
    await withLoading(api.delete(`/auth/tokens/${encodeURIComponent(id)}`))
    await fetchTokens()
  }

  return { tokens, fetchTokens, mint, revoke }
}
