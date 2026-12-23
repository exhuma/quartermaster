import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { useKitPlaces } from '@/composables/useKitPlaces'
import { useMe } from '@/composables/useMe'
import { useTeams } from '@/composables/useTeams'

const team = (id: string, may_edit: boolean, editable_here: boolean) => ({
  id,
  title: id,
  may_edit,
  editable_here,
  git: null,
})

beforeEach(() => {
  vi.mocked(api.get).mockReset()
  useTeams().teams.value = [
    team('design', true, true),
    team('events', true, false),
    team('legal', false, true),
  ]
  useMe().me.value = { sub: 'a', label: 'a', admin: false, editor: true }
})

describe('useKitPlaces', () => {
  it('offers only the catalogs the user may write to', async () => {
    const { places, load } = useKitPlaces()
    await load()
    expect(places.value.map((p) => p.key)).toEqual(['team/design', 'private'])
    expect(api.get).not.toHaveBeenCalled()
  })

  it('offers the company-wide catalog to an admin when it is writable', async () => {
    useMe().me.value = { sub: 'a', label: 'a', admin: true, editor: false }
    vi.mocked(api.get).mockResolvedValue({
      may_edit: true,
      editable_here: true,
    })
    const { places, load } = useKitPlaces()
    await load()
    expect(places.value.map((p) => p.key)).toContain('company-wide')

    vi.mocked(api.get).mockResolvedValue({
      may_edit: true,
      editable_here: false,
    })
    await load()
    expect(places.value.map((p) => p.key)).not.toContain('company-wide')
  })
})
