// Canonical TypeScript types for business objects crossing the API
// boundary (module-vue-vuetify: business-object-typing).

import type { Offer } from './offer'

/** Where a kit comes from, seen by one caller. */
export interface KitSource {
  /** `subscribed`: another team's, which a team of the user subscribes to;
   * `offered`: another team's, which none does. `team` names the owner. */
  kind: 'company-wide' | 'team' | 'subscribed' | 'offered' | 'private'
  team: string | null
  title: string | null
}

/** A list of mandatory kits: the company-wide one or a team's. */
export interface MandatoryList {
  scope: 'company-wide' | 'team'
  team: string | null
  title: string | null
}

export interface TeamRef {
  id: string
  title: string
}

/** What the server says about a kit for the caller besides its name. */
export interface KitFacts {
  source: KitSource
  mandatory: boolean
  // The lists that make it mandatory for the caller.
  mandatory_by: MandatoryList[]
  // Whether this caller may change the kit now.
  editable: boolean
  // False when the kit cannot be changed over REST at all: its layer is
  // read-only (e.g. synced from git) or it is another team's.
  editable_here: boolean
}

export interface KitInfo extends KitFacts {
  // The kit's address: `name`, or `team/name` when the name is taken.
  name: string
  // Visible only to its owner, who may always edit it.
  private: boolean
  description: string
  versions: string[]
  latest_version: string
  // Set when the kit's index is malformed: the kit is listed but flagged so it
  // can be surfaced and fixed (see app/kits.py list_all_kits).
  broken?: boolean
  error?: string | null
}

export interface KitDetail extends KitFacts {
  name: string
  versions: string[]
  // The newest one the caller's agents get; all, when they get none.
  latest_version: string
  applicability: Record<string, unknown>
  /** Set when its team offers it to the others. */
  offer: Offer | null
}

export interface SectionMeta {
  id: string
  title: string
  gloss: string
  always_load: boolean
  bytes: number
}

export interface KitOutline {
  name: string
  version: string
  summary: string
  /** Ids of the fields of work this major is made for; none fits all. */
  domains: string[]
  sections: SectionMeta[]
}

export interface SectionContent {
  id: string
  title: string
  gloss: string
  always_load: boolean
  body: string
}

// A kit's optional applicability.json. Kits are selected by their
// descriptions; this only adds what a description cannot say.
export interface Applicability {
  requires_tools?: string[]
}

export interface KitSearchSectionMatch {
  id: string
  title: string
  snippet: string
  score: number
}

export interface KitSearchResult {
  name: string
  version: string
  score: number
  summary: string
  matched_fields: string[]
  sections: KitSearchSectionMatch[]
}

export interface KitSearchResponse {
  query: string
  results: KitSearchResult[]
}

/** The kits an agent would get for a task (POST /api/kit-suggestions). */
export interface KitSuggestions {
  /** `low` when probably no kit fits the task. */
  confidence: 'low' | 'medium'
  /** Best match first. */
  kits: KitSuggestion[]
  /** Offered kits that fit and that the user's agents do not get. */
  offers: Offer[]
  /** What the context of the work did to the answer. */
  context: {
    /** `skipped`: it could not be judged yet, so nothing was left out. */
    state: 'none' | 'applied' | 'skipped'
    matched: { id: string; score: number }[]
    /** Per field, the kits left out and how many of them are mandatory. */
    left_out: { id: string; kits: number; mandatory: number }[]
  }
}

export interface KitSuggestion {
  /** The kit's address: its name, or `team/name`. */
  name: string
  description: string
  /** The fields it is made for, when it is unclear whether the context is
   * about one of them; else empty. */
  only_for: string[]
  /** Sent with its content, offered to open, or mandatory. */
  delivery: 'inlined' | 'listed' | 'mandatory'
  mandatory: boolean
  reason: {
    /** False when the kit is only here because it is mandatory. */
    task_match: boolean
    mandatory_by: MandatoryList[]
  }
  source: KitSource
}

export interface VersionCompare {
  changes: { version: string; summary: string }[]
  user_facing_warning: boolean
}

export interface AppToken {
  id: string
  user: string
  user_label: string
  label: string
  created: string
  last_login: string
}

export interface MintedToken extends AppToken {
  token: string
}

export interface IntegrationInfo {
  agents_md_block: string
  server_origin: string
  mcp_url: string
  oidc_issuer: string
  webui_client_id: string
  mcp_client_id: string | null
  oauth_scopes: string[]
  oauth_metadata_url: string
  copilot_auth_enabled: boolean
  api_media_type: string
  client_registration_url: string
}
