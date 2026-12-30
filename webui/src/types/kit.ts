// Canonical TypeScript types for business objects crossing the API
// boundary (module-vue-vuetify: business-object-typing).

/** What a kit or a prompt of a space is called. */
export interface EntryName {
  /** Its name in its space. */
  name: string
  /** The short name of the space. */
  space: string
  /** What the agents of the user call it: `name`, or `space/name` when
   * another space of theirs has one of the same name. */
  address: string
}

export interface KitInfo extends EntryName {
  description: string
  versions: string[]
  latest_version: string
  /** Whether it applies to everybody who gets the kits of its space. */
  mandatory: boolean
  /** The spaces of the user that get it from its own space by a subscription,
   * each with the version it is held at. Empty in one's own space. */
  subscriptions: { space: string; held: string | null }[]
  /** Why it cannot be served; null for a kit that can. */
  error: string | null
}

export interface KitDetail extends KitInfo {
  /** Its applicability.json. Kits are selected by their descriptions; this
   * only adds what a description cannot say. */
  applicability: { requires_tools?: string[] }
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

export interface KitSearchSectionMatch {
  id: string
  title: string
  snippet: string
  score: number
}

export interface KitSearchResult {
  /** The address of the kit. */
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
  /** What the context of the work did to the answer. */
  context: {
    /** `skipped`: it could not be judged yet, so nothing was left out. */
    state: 'none' | 'applied' | 'skipped'
    matched: { id: string; score: number }[]
    /** Per field, the kits left out and how many of them are mandatory. */
    left_out: { id: string; kits: number; mandatory: number }[]
  }
}

export interface KitSuggestion extends EntryName {
  description: string
  /** The fields it is made for, when it is unclear whether the context is
   * about one of them; else empty. */
  only_for: string[]
  /** Sent with its content, offered to open, or mandatory. */
  delivery: 'inlined' | 'listed' | 'mandatory'
  mandatory: boolean
  /** False when the kit is only here because it is mandatory. */
  task_match: boolean
}

export interface VersionCompare {
  changes: { version: string; summary: string }[]
  user_facing_warning: boolean
}

export interface AppToken {
  id: string
  name: string
  owner_id: string
  owner_name: string
  created_at: string
}

export interface MintedToken {
  id: string
  name: string
  token: string
}

export interface IntegrationInfo {
  agents_md_block: string
  server_origin: string
  mcp_url: string
  oidc_issuer: string
  mcp_client_id: string | null
  oauth_scopes: string[]
  oauth_metadata_url: string
  api_media_type: string
}
