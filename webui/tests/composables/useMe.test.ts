import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  ApiError: class ApiError extends Error {},
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { useMe } from '@/composables/useMe'

const mockApi = api as unknown as { get: ReturnType<typeof vi.fn> }

beforeEach(() => {
  vi.clearAllMocks()
})

describe('useMe', () => {
  it.each([
    [true, false],
    [false, true],
  ])('reports admin %s and editor %s apart', async (admin, editor) => {
    mockApi.get.mockResolvedValue({ sub: 's', label: 'A', admin, editor })
    const { isAdmin, isEditor, fetchMe } = useMe()
    await fetchMe()
    expect(mockApi.get).toHaveBeenCalledWith('/api/me')
    expect([isAdmin.value, isEditor.value]).toEqual([admin, editor])
  })

  it('drops all rights when they cannot be fetched again', async () => {
    const { isAdmin, isEditor, error, fetchMe } = useMe()
    mockApi.get.mockResolvedValue({ sub: 's', admin: true, editor: true })
    await fetchMe()
    mockApi.get.mockRejectedValue(new Error('boom'))
    await fetchMe()
    expect(error.value).toBe('boom')
    expect([isAdmin.value, isEditor.value]).toEqual([false, false])
  })
})
