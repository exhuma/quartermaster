import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  ApiError: class ApiError extends Error {},
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { teamKitRoute, useKits } from '@/composables/useKits'

const mockApi = api as unknown as { get: ReturnType<typeof vi.fn> }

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
