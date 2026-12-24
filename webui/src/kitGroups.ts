// How the kits list is divided: who the kits belong to, and what starts open.

import type { KitInfo, TeamRef } from '@/types/kit'

export interface KitGroup {
  /** Stable, for remembering whether the group is open. */
  key: string
  title: string
  kits: KitInfo[]
  /** Whether it starts open. */
  open: boolean
}

/** Groups at most this long are shown whole; longer ones start with a part. */
export const SHORT_GROUP = 10
/** How many kits a long group shows before "n more". */
export const FIRST_PART = 7
/** The same, when there is nothing to fold: like the list was before. */
export const FIRST_PART_UNFOLDED = 50

/** Return the key of the group a kit is in. */
export function groupKeyOf(kit: KitInfo): string {
  if (kit.private) return 'private'
  const { kind, team } = kit.source
  if (kind === 'team') return `team:${team}`
  return kind === 'subscribed' ? 'subscribed' : 'company-wide'
}

/**
 * Divide kits into groups: the user's own, one per team of theirs, what
 * these subscribe to and the company-wide ones. Empty groups are left out.
 * Own groups start open, the rest folded, unless there is no team involved:
 * then there is nothing worth folding and every group starts open.
 */
export function groupKits(kits: KitInfo[], teams: TeamRef[]): KitGroup[] {
  const own = kits.filter((kit) => kit.private)
  const company = kits.filter(
    (kit) => !kit.private && kit.source.kind === 'company-wide'
  )
  const subscribed = kits.filter(
    (kit) => !kit.private && kit.source.kind === 'subscribed'
  )
  const teamKits = kits.filter(
    (kit) => !kit.private && kit.source.kind === 'team'
  )
  const known = teams.map(({ id, title }) => ({ id, title }))
  for (const { source } of teamKits) {
    if (!known.some((team) => team.id === source.team)) {
      known.push({ id: source.team ?? '', title: source.title ?? '' })
    }
  }
  const groups: Omit<KitGroup, 'open'>[] = [
    { key: 'private', title: 'Only you', kits: own },
    ...known.map(({ id, title }) => ({
      key: `team:${id}`,
      title,
      kits: teamKits.filter((kit) => kit.source.team === id),
    })),
    { key: 'subscribed', title: 'From other teams', kits: subscribed },
    { key: 'company-wide', title: 'Company-wide', kits: company },
  ].filter((group) => group.kits.length)
  const folding = teamKits.length > 0 || subscribed.length > 0
  return groups.map((group) => ({
    ...group,
    open: !folding || group.key === 'private' || group.key.startsWith('team:'),
  }))
}
