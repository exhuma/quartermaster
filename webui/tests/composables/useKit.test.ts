import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  ApiError: class ApiError extends Error {},
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { useKit } from '@/composables/useKit'

const mockApi = api as unknown as { get: ReturnType<typeof vi.fn> }

beforeEach(() => {
  vi.clearAllMocks()
  mockApi.get.mockResolvedValue({})
})

describe('useKit', () => {
  it('names the space, and encodes names in paths', async () => {
    const kit = { name: 'weird name', space: 'crew' }
    await useKit(kit).getSection('v1', 'core')
    expect(mockApi.get).toHaveBeenCalledWith(
      '/api/kits/weird%20name/versions/v1/sections/core?space=crew'
    )
  })

  it('names both versions to compare', async () => {
    await useKit({ name: 'a', space: 'crew' }).compareVersions('v1', 'v2')
    expect(mockApi.get).toHaveBeenCalledWith(
      '/api/kits/a/compare?space=crew&from=v1&to=v2'
    )
  })
})
