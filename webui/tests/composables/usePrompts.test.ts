import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  ApiError: class ApiError extends Error {},
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { usePrompts } from '@/composables/usePrompts'

const mockApi = api as unknown as { get: ReturnType<typeof vi.fn> }

beforeEach(() => {
  vi.clearAllMocks()
})

describe('usePrompts', () => {
  it('captures an error message on failure', async () => {
    mockApi.get.mockRejectedValue(new Error('boom'))
    const { error, fetchPrompts } = usePrompts()
    await fetchPrompts()
    expect(error.value).toBe('boom')
  })

  it('reads a prompt of the named space', async () => {
    mockApi.get.mockResolvedValue({ body: 'body text' })
    const prompt = { name: 'p', space: 'crew' }
    const { body } = await usePrompts().fetchPrompt(prompt)
    expect(mockApi.get).toHaveBeenCalledWith('/api/prompts/p?space=crew')
    expect(body).toBe('body text')
  })
})
