// The payloads of server/app/routers/metrics.py, as far as the UI uses them.

import type { EntryName } from './kit'

export type MetricsWindow = '24h' | '7d' | '30d'

/** Size of one time bucket. */
export type MetricsGranularity = '1h' | '1d'

export interface MetricsMeta {
  window: MetricsWindow
  granularity: MetricsGranularity
  /** Unix time in seconds. */
  generated_at: number
  retention_days: number
  /** False when the server does not record usage. */
  store_enabled: boolean
}

/** Use of one kit. Kits of the user that nobody used are listed with zeros. */
export interface KitSelection extends EntryName {
  /** How often a search suggested the kit. */
  offered: number
  /** How often an agent opened it. */
  fetched: number
  /** How often an agent opened it although no search had suggested it. */
  fetched_unoffered: number
}

/** What became of suggested kits, each counted once per conversation. */
export interface FollowUp {
  /** Came with their text. */
  sent: number
  /** Came as a pointer, for the agent to open. */
  listed: number
  /** How many of those the agent opened. */
  opened: number
  /** How many more it may have opened: the call named no conversation. */
  maybe_opened: number
}

/** What the contexts of agents did, in searches. */
export interface ContextUse {
  calls: number
  given: number
  /** With a context the server could not judge. */
  skipped: number
  left_out: number
  /** Repeated with another context after kits were left out. */
  asked_again: number
  /** Only fields the viewer may know of. */
  domains: {
    domain: string
    fits: number
    unclear: number
    left_out: number
  }[]
}

export interface ToolLatency {
  tool: string
  calls: number
  errors: number
  p50_ms: number
  p95_ms: number
}

export interface MetricsOverview {
  meta: MetricsMeta
  kit_selection: KitSelection[]
  selection_quality: {
    /** Opened kits that could be matched to a search of the same agent. */
    linked: number
    /** Share of those the search had suggested, 0 to 1. */
    recall_proxy: number
  }
  kit_followups: Record<'mandatory' | 'matching' | 'unsure', FollowUp>
  context_use: ContextUse
  /** Searches per time bucket; buckets without searches are left out. */
  tokens_timeseries: { day: string; resolves: number }[]
  resolve_health: {
    total_calls: number
    /** Share of searches that found no kit, 0 to 1. */
    clarification_rate: number
    response_tokens_p50: number
  }
  tool_latency: ToolLatency[]
}

/** Use of each version of one kit (`/api/kits/{name}/version-adoption`). */
export interface KitVersionAdoption {
  meta: MetricsMeta & { kit: string; available_versions: string[] }
  granularity: MetricsGranularity
  /** Oldest first. */
  versions: string[]
  buckets: { day: string; counts: Record<string, number> }[]
}
