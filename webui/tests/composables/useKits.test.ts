import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), delete: vi.fn() },
  ApiError: class ApiError extends Error {},
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { teamKitRoute, useKits } from '@/composables/useKits'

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
    await createKit('module-new', 'A summary', { scope: 'company-wide' })
    await createKit('module-new', 'A summary', {
      scope: 'team',
      team: 'design',
    })
    await createKit('module-new', 'A summary', { scope: 'private' })
    const [, body] = mockApi.post.mock.calls[0]
    expect(mockApi.post.mock.calls.map((call) => call[0])).toEqual([
      '/api/kits',
      '/api/kits/layers/design',
      '/api/private-kits',
    ])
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

  it('opens the kit of the named team when the user sees two of a name', async () => {
    const kit = (name: string, team: string) => ({ name, source: { team } })
    mockApi.get.mockImplementation(async (path: string) =>
      path === '/api/private-kits'
        ? []
        : [kit('brand', 'design'), kit('events/brand', 'events')]
    )
    await useKits().fetchKits()
    const nameOf = (team: string) =>
      (teamKitRoute('brand', { team }) as { params: { name: string } }).params
        .name
    expect(nameOf('design')).toBe('brand')
    expect(nameOf('events')).toBe('events/brand')
    expect(nameOf('legal')).toBe('legal/brand')
  })
})
