// The team pages (GET /api/teams, GET /api/company-catalog).

import type { KitSource, MandatoryList, TeamRef } from './kit'

export interface TeamSummary {
  /** Null for the company-wide catalog. */
  id: string | null
  title: string
  /** The caller has the right to change it. */
  may_edit: boolean
  /** False when it is managed in git. */
  editable_here: boolean
  git: { source_url: string | null; rules_file: string } | null
}

/** One of the caller's teams, as the list has it. */
export type OwnTeam = TeamSummary & TeamRef

export interface MandatoryKit {
  /** What the team's agents call it: `name` or `team/name`. */
  address: string
  description: string
  broken: boolean
  source: KitSource
  mandatory_by: MandatoryList[]
  /** The caller can take it off the list of this catalog. */
  removable: boolean
}

/** A mandatory kit agents can no longer get. */
export interface UnseenEntry {
  address: string
  /** The team its address names, if any. */
  team: string | null
  team_title: string | null
}

/** A kit of another team that the team subscribes to. */
export interface Subscription {
  /** `team/name`. */
  address: string
  /** The team that owns the kit. */
  team: TeamRef
  description: string
  /** The major version the team follows. */
  version: string
  /** Null when the kit is not available. */
  latest_version: string | null
  /** False when agents do not get it: it is no longer offered. */
  available: boolean
}

/** A kit of the team that others can subscribe to. */
export interface TeamOffer {
  kit: string
  description: string
  /** The day it was offered, an ISO date. */
  since: string
  /** The team has no such kit any more. */
  missing: boolean
  subscribers: TeamRef[]
}

export interface TeamPage extends TeamSummary {
  agents_get: {
    mandatory: MandatoryKit[]
    unseen: UnseenEntry[]
    /** How many more kits agents get when they match the task. */
    other_kits: number
  }
  subscriptions: Subscription[]
  offers: TeamOffer[]
  /** Parts of the rules file without effect. */
  problems: string[]
}

/** A kit that can be made mandatory. */
export interface MandatoryCandidate {
  address: string
  description: string
  source: KitSource
}

/** A kit in a team's own catalog. */
export interface TeamKit {
  name: string
  description: string
  broken: boolean
}
