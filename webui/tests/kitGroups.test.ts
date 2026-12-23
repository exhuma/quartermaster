import { describe, expect, it } from 'vitest'

import { groupKits } from '@/kitGroups'
import type { KitInfo } from '@/types/kit'

function kit(name: string, kind: string, team: string | null = null): KitInfo {
  const title = team && team[0].toUpperCase() + team.slice(1)
  return {
    name,
    private: kind === 'private',
    source: { kind, team, title },
  } as KitInfo
}

const design = { id: 'design', title: 'Design' }
const events = { id: 'events', title: 'Events' }

describe('groupKits', () => {
  const kits = [
    kit('mine', 'private'),
    kit('brand', 'team', 'design'),
    kit('stage', 'team', 'events'),
    kit('a11y', 'subscribed', 'programming'),
    kit('tone', 'company-wide'),
  ]

  it('opens the groups of the user and folds the others', () => {
    const groups = groupKits(kits, [design, events])
    expect(groups.map((g) => [g.title, g.open])).toEqual([
      ['Only you', true],
      ['Design', true],
      ['Events', true],
      ['From other teams', false],
      ['Company-wide', false],
    ])
  })

  it('leaves out empty groups and folds nothing without teams', () => {
    const groups = groupKits(
      [kit('mine', 'private'), kit('t', 'company-wide')],
      []
    )
    expect(groups.map((g) => [g.key, g.open])).toEqual([
      ['private', true],
      ['company-wide', true],
    ])
  })
})
