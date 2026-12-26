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
  it('reads private kits from their own endpoint', async () => {
    await useKit('a', true).getSection('v1', 'invariant')
    expect(mockApi.get).toHaveBeenCalledWith(
      '/api/private-kits/a/versions/v1/sections/invariant'
    )
  })

  it('encodes names in paths', async () => {
    await useKit('weird name').getOutline('v1')
    expect(mockApi.get).toHaveBeenCalledWith(
      '/api/kits/weird%20name/versions/v1/outline'
    )
  })

  it('reads the kit of a team from its layer', async () => {
    await useKit('design/tone').getOutline('v1')
    expect(mockApi.get).toHaveBeenCalledWith(
      '/api/kits/layers/design/tone/versions/v1/outline'
    )
  })

  it('names both versions to compare', async () => {
    await useKit('a').compareVersions('v1', 'v2')
    expect(mockApi.get).toHaveBeenCalledWith(
      '/api/kits/a/compare?from=v1&to=v2'
    )
  })
})
