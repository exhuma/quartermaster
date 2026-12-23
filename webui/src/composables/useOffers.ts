// The kits teams offer to each other, and which of the user's teams could
// subscribe to them. Errors are thrown to the caller.

import { api } from '@/api'
import type { Offer } from '@/types/offer'
import type { OwnTeam } from '@/types/team'
import { useLoading } from './useLoading'

const { withLoading } = useLoading()

/** Return every offer, the latest first. */
export function getOffers(): Promise<Offer[]> {
  return withLoading(api.get<Offer[]>('/api/offers'))
}

/** Return the major version a team of the user follows, if it subscribes. */
export function versionOf(offer: Offer, team: string): string | undefined {
  return offer.subscribed_by.find(({ id }) => id === team)?.version
}

/** Return the teams the user can give the latest version of an offered kit. */
export function teamsToSubscribe(offer: Offer, teams: OwnTeam[]): OwnTeam[] {
  return teams.filter(
    ({ id, may_edit }) =>
      may_edit &&
      id !== offer.team.id &&
      versionOf(offer, id) !== offer.latest_version
  )
}
