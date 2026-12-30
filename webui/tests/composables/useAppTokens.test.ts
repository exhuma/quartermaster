import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), delete: vi.fn() },
  ApiError: class ApiError extends Error {},
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { useAppTokens } from '@/composables/useAppTokens'

const mockApi = api as unknown as {
  get: ReturnType<typeof vi.fn>
  post: ReturnType<typeof vi.fn>
  delete: ReturnType<typeof vi.fn>
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('useAppTokens', () => {
  it('mints a token and refreshes the list', async () => {
    mockApi.post.mockResolvedValue({ id: '1', name: 'l', token: 'secret' })
    mockApi.get.mockResolvedValue({ tokens: [{ id: '1', name: 'l' }] })
    const { mint, tokens } = useAppTokens()
    const minted = await mint('l')
    expect(minted.token).toBe('secret')
    expect(mockApi.post).toHaveBeenCalledWith('/auth/tokens', { name: 'l' })
    expect(mockApi.get).toHaveBeenCalledWith('/auth/tokens')
    expect(tokens.value).toHaveLength(1)
  })

  it('revokes by id and refreshes the list of everybody for admins', async () => {
    mockApi.delete.mockResolvedValue(null)
    mockApi.get.mockResolvedValue({ tokens: [] })
    const { revoke } = useAppTokens({ everyone: true })
    await revoke('abc')
    expect(mockApi.delete).toHaveBeenCalledWith('/auth/tokens/abc')
    expect(mockApi.get).toHaveBeenCalledWith('/auth/tokens?everyone=true')
  })
})
