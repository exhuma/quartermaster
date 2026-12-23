import { describe, expect, it } from 'vitest'

import { provenanceText } from '@/format'
import type { KitDetail } from '@/types/kit'
import type { Offer } from '@/types/offer'

const design = { scope: 'team', team: 'design', title: 'Design' } as const
const everyone = { scope: 'company-wide', team: null, title: null } as const

function facts(over: Partial<KitDetail>, kind = 'team', team = 'design') {
  return {
    source: { kind, team, title: team && 'Design' },
    mandatory: false,
    mandatory_by: [],
    offer: null,
    ...over,
  } as KitDetail
}

function offer(subscribers: number, ...subscribed_by: Offer['subscribed_by']) {
  return { subscribers, subscribed_by } as Offer
}

const programming = { id: 'programming', title: 'Programming', version: 'v1' }
const events = { id: 'events', title: 'Events', version: 'v2' }

describe('provenanceText', () => {
  it.each([
    [
      facts({ offer: offer(2) }),
      'From Design. Offered to other teams: 2 teams subscribe. Not mandatory.',
    ],
    [
      facts({ mandatory: true, mandatory_by: [design] }),
      'From Design. Not offered to other teams. Mandatory for Design.',
    ],
    [
      facts(
        { mandatory: true, mandatory_by: [design, everyone] },
        'company-wide',
        ''
      ),
      'From the company-wide catalog. Mandatory for everyone.',
    ],
    [
      facts({ offer: offer(3, programming, events) }, 'subscribed'),
      'From Design. Subscribed by Programming (v1) and Events (v2). Not mandatory.',
    ],
    [
      facts({ offer: offer(3) }, 'offered'),
      'Offered by Design. Your agents get it only when your team subscribes.',
    ],
  ])('words %#', (kit, text) => {
    expect(provenanceText(kit, false)).toBe(text)
  })

  it('says that a private kit is only for the user', () => {
    expect(provenanceText(facts({}, 'private', ''), true)).toBe(
      'Only you can see this kit.'
    )
  })
})
