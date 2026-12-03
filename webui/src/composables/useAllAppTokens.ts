// Editor-only view of every user's app tokens: list and revoke. The server
// enforces the role.

import { ref } from 'vue'

import { api } from '@/api'
import type { AppToken } from '@/types/kit'
import { useLoading } from './useLoading'

const tokens = ref<AppToken[]>([])

const { withLoading } = useLoading()

export function useAllAppTokens() {
  async function fetchTokens(): Promise<void> {
    tokens.value = await withLoading(
      api.get<AppToken[]>('/api/admin/app-tokens')
    )
  }

  async function revoke(id: string): Promise<void> {
    await withLoading(
      api.delete(`/api/admin/app-tokens/${encodeURIComponent(id)}`)
    )
    await fetchTokens()
  }

  return { tokens, fetchTokens, revoke }
}
