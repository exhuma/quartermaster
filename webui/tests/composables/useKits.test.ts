import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
  ApiError: class ApiError extends Error {},
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { useKits } from '@/composables/useKits'

const mockApi = api as unknown as {
  get: ReturnType<typeof vi.fn>
  post: ReturnType<typeof vi.fn>
  delete: ReturnType<typeof vi.fn>
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('useKits', () => {
  it('lists private kits before the shared ones', async () => {
    mockApi.get.mockImplementation(async (path: string) =>
      path === '/api/private-kits' ? [{ name: 'mine' }] : [{ name: 'shared' }]
    )
    const { kits, fetchKits } = useKits()
    await fetchKits()
    expect(kits.value).toEqual([
      { name: 'mine', private: true },
      { name: 'shared', private: false },
    ])
  })

  it('captures an error message on failure', async () => {
    mockApi.get.mockRejectedValue(new Error('boom'))
    const { error, fetchKits } = useKits()
    await fetchKits()
    expect(error.value).toBe('boom')
  })

  it('posts a kit without applicability on create then refetches', async () => {
    mockApi.post.mockResolvedValue({})
    mockApi.get.mockResolvedValue([])
    const { createKit } = useKits()
    await createKit('module-new', 'A summary', false)
    const [path, body] = mockApi.post.mock.calls[0]
    expect(path).toBe('/api/kits')
    expect(body.name).toBe('module-new')
    expect(body.sections[0].always_load).toBe(true)
    expect(body.applicability).toBeUndefined()
    expect(mockApi.get).toHaveBeenCalled()
  })

  it('deletes a shared or a private kit then refetches', async () => {
    mockApi.delete.mockResolvedValue(null)
    mockApi.get.mockResolvedValue([])
    const { deleteKit } = useKits()
    await deleteKit('old', false)
    await deleteKit('old', true)
    expect(mockApi.delete.mock.calls).toEqual([
      ['/api/kits/old'],
      ['/api/private-kits/old'],
    ])
    expect(mockApi.get).toHaveBeenCalled()
  })
})
