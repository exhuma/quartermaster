// What spaces offer to each other, and what they take.

interface SharedKit {
  name: string
  description: string
  versions: string[]
  /** Whether it is mandatory for everybody who gets it. */
  mandatory: boolean
  /** Why it cannot be loaded; null for a kit that can. */
  error: string | null
}

export interface OfferedKit extends SharedKit {
  latest_version: string
  /** The day of the offer; null when the space offers everything. */
  since: string | null
}

export interface Offer {
  /** The short name of the space. */
  space: string
  space_name: string
  kits: OfferedKit[]
}

export interface SubscribedKit extends SharedKit {
  /** The version it stays at; null when it follows new ones. */
  held: string | null
  /** Only an available kit reaches agents. */
  state: 'available' | 'not_offered' | 'version_missing'
}

/** What a space takes from one other space. */
export interface Subscription {
  /** The short name of the other space. */
  provider: string
  /** Null when the other space offers nothing (any more). */
  provider_name: string | null
  /** Every kit it offers, now and later. */
  everything: boolean
  kits: SubscribedKit[]
}

/** What to take from a space: single kits, each with the version to hold. */
export interface SubscriptionChange {
  everything: boolean
  kits: Record<string, string | null>
}
