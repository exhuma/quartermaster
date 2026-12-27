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
  it('lists private prompts before the shared ones', async () => {
    mockApi.get.mockImplementation(async (path: string) =>
      path === '/api/private-prompts'
        ? [{ name: 'mine' }]
        : [{ name: 'shared' }]
    )
    const { prompts, fetchPrompts } = usePrompts()
    await fetchPrompts()
    expect(prompts.value).toEqual([
      { name: 'mine', private: true },
      { name: 'shared', private: false },
    ])
  })

  it('captures an error message on failure', async () => {
    mockApi.get.mockRejectedValue(new Error('boom'))
    const { error, fetchPrompts } = usePrompts()
    await fetchPrompts()
    expect(error.value).toBe('boom')
  })

  it('fetches a single prompt detail', async () => {
    mockApi.get.mockResolvedValue({
      name: 'p',
      title: 't',
      description: 'd',
      source_layer: 'base',
      body: 'body text',
    })
    const { fetchPrompt } = usePrompts()
    const detail = await fetchPrompt('p', false)
    expect(mockApi.get).toHaveBeenCalledWith('/api/prompts/p')
    expect(detail.body).toBe('body text')
  })
})
