import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
  ApiError: class ApiError extends Error {},
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { useKitEditor } from '@/composables/useKitEditor'

const mockApi = api as unknown as {
  get: ReturnType<typeof vi.fn>
  put: ReturnType<typeof vi.fn>
  delete: ReturnType<typeof vi.fn>
}

beforeEach(() => {
  vi.clearAllMocks()
  for (const call of Object.values(mockApi)) call.mockResolvedValue({})
})

describe('useKitEditor', () => {
  it('saves a section under its id', async () => {
    const content = { title: 'T', gloss: 'G', always_load: true, body: 'B' }
    await useKitEditor('a').saveSection('v1', { id: 'invariant', ...content })
    expect(mockApi.put).toHaveBeenCalledWith(
      '/api/kits/a/versions/v1/sections/invariant',
      content
    )
  })

  it('reads private kits from their own endpoint', async () => {
    await useKitEditor('a', true).getSection('v1', 'invariant')
    expect(mockApi.get).toHaveBeenCalledWith(
      '/api/private-kits/a/versions/v1/sections/invariant'
    )
  })

  it('encodes names in paths', async () => {
    await useKitEditor('weird name').getOutline('v1')
    expect(mockApi.get).toHaveBeenCalledWith(
      '/api/kits/weird%20name/versions/v1/outline'
    )
  })

  it('reads the kit of a team from its layer', async () => {
    await useKitEditor('design/tone').getOutline('v1')
    expect(mockApi.get).toHaveBeenCalledWith(
      '/api/kits/layers/design/tone/versions/v1/outline'
    )
  })

  it('names both versions to compare', async () => {
    await useKitEditor('a').compareVersions('v1', 'v2')
    expect(mockApi.get).toHaveBeenCalledWith(
      '/api/kits/a/compare?from=v1&to=v2'
    )
  })
})
