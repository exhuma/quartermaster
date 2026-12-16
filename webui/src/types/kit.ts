// Canonical TypeScript types for business objects crossing the API
// boundary (module-vue-vuetify: business-object-typing).

export interface KitInfo {
  name: string
  // Visible only to its owner, who may always edit it.
  private: boolean
  description: string
  versions: string[]
  latest_version: string
  source_layer: string | null
  // False when the kit's owning layer is read-only for the REST surface
  // (e.g. an externally-synced layer): the web UI hides its edit affordances.
  editable: boolean
  // Set when the kit's index is malformed: the kit is listed but flagged so it
  // can be surfaced and fixed (see app/kits.py list_all_kits).
  broken?: boolean
  error?: string | null
}

export interface KitDetail {
  name: string
  versions: string[]
  latest_version: string
  source_layer: string | null
  // See KitInfo.editable — mirrors the owning layer's REST read-only state.
  editable: boolean
  applicability: Record<string, unknown>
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
  always_select?: boolean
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

/** The kits an agent would get for a task (GET /api/kit-suggestions). */
export interface KitSuggestions {
  /** `low` when probably no kit fits the task. */
  confidence: 'low' | 'medium'
  /** Best match first. */
  kits: KitSuggestion[]
}

export interface KitSuggestion {
  name: string
  description: string
  /** Sent with its content, offered to open, or offered for every task. */
  delivery: 'inlined' | 'listed' | 'always'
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
