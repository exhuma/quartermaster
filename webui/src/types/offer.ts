// A kit a team offers to the others (GET /api/offers).

import type { TeamRef } from './kit'

export interface Offer {
  /** `team/name`. */
  address: string
  /** The team that owns the kit. */
  team: TeamRef
  description: string
  /** The day it was offered, an ISO date. */
  since: string
  latest_version: string
  /** How many teams subscribe. */
  subscribers: number
  /** Those of them the user is in, with the major version each follows. */
  subscribed_by: (TeamRef & { version: string })[]
}
