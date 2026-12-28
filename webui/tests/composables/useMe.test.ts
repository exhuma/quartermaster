import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  ApiError: class ApiError extends Error {
    constructor(public status: number) {
      super(`status ${status}`)
    }
  },
  errorMessage: (err: Error) => err.message,
}))

import { api, ApiError } from '@/api'
import { useMe } from '@/composables/useMe'

const mockApi = api as unknown as { get: ReturnType<typeof vi.fn> }

beforeEach(() => {
  vi.clearAllMocks()
})

describe('useMe', () => {
  it.each([
    [true, false],
    [false, true],
  ])('reports admin %s whatever editor %s is', async (admin, editor) => {
    mockApi.get.mockResolvedValue({ sub: 's', label: 'A', admin, editor })
    const { isAdmin, fetchMe } = useMe()
    await fetchMe()
    expect(mockApi.get).toHaveBeenCalledWith('/api/me')
    expect(isAdmin.value).toBe(admin)
  })

  it('drops all rights when they cannot be fetched again', async () => {
    const { isAdmin, error, fetchMe } = useMe()
    mockApi.get.mockResolvedValue({ sub: 's', admin: true, editor: true })
    await fetchMe()
    mockApi.get.mockRejectedValue(new Error('boom'))
    await fetchMe()
    expect(error.value).toEqual({ kind: 'unknown', text: 'boom' })
    expect(isAdmin.value).toBe(false)
  })

  it.each([
    [403, 'forbidden'],
    [503, 'unavailable'],
    [500, 'unknown'],
    [401, undefined],
  ])('tells a failure with status %s apart', async (status, kind) => {
    const { error, fetchMe } = useMe()
    mockApi.get.mockRejectedValue(new ApiError(status, null))
    await fetchMe()
    expect(error.value?.kind).toBe(kind)
  })
})
