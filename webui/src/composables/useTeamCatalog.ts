// Reading and changing what a team's agents get and what the team
// subscribes to and offers.
// Every change returns the refreshed page. Errors are thrown to the caller.

import { api } from '@/api'
import type { MandatoryCandidate, TeamKit, TeamPage } from '@/types/team'
import { useLoading } from './useLoading'

const { withLoading } = useLoading()
const enc = encodeURIComponent

/** Most kits a search finds. */
export const SEARCH_LIMIT = 20

/** Work on the catalog of a team, or the company-wide one for null. */
export function useTeamCatalog(id: string | null) {
  const catalog = id === null ? '/api/company-catalog' : `/api/teams/${enc(id)}`
  const path = (list: string, address: string) =>
    `${catalog}/${list}/${address.split('/').map(enc).join('/')}`

  return {
    getPage: () => withLoading(api.get<TeamPage>(catalog)),
    findCandidates: (query: string) =>
      withLoading(
        api.get<MandatoryCandidate[]>(
          `${catalog}/mandatory-candidates?q=${enc(query)}&limit=${SEARCH_LIMIT}`
        )
      ),
    makeMandatory: (address: string) =>
      withLoading(api.put<TeamPage>(path('mandatory', address))),
    stopMandatory: (address: string) =>
      withLoading(api.delete<TeamPage>(path('mandatory', address))),

    // Teams only.
    getOwnKits: () =>
      withLoading(api.get<TeamKit[]>(`/api/kits/layers/${enc(id ?? '')}`)),
    offer: (kit: string) => withLoading(api.put<TeamPage>(path('offers', kit))),
    withdraw: (kit: string) =>
      withLoading(api.delete<TeamPage>(path('offers', kit))),
    /** Subscribe to `team/name`, or follow another major version of it. */
    subscribe: (address: string, version: string) =>
      withLoading(
        api.put<TeamPage>(path('subscriptions', address), { version })
      ),
    unsubscribe: (address: string) =>
      withLoading(api.delete<TeamPage>(path('subscriptions', address))),
  }
}
