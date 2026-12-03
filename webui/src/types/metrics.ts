// Types for the in-app Metrics dashboard payload
// (GET /api/metrics/overview). Mirrors app/routers/metrics.py::build_overview.

export type MetricsWindow = '24h' | '7d' | '30d'

// Time-series bucket size. '1h' is useful for watching the 24h window evolve
// live; '1d' is the long-view default.
export type MetricsGranularity = '1h' | '1d'

export interface MetricsMeta {
  window: MetricsWindow
  granularity: MetricsGranularity
  generated_at: number
  retention_days: number
  store_enabled: boolean
  // OTLP export state, for the UI badge: exporting | inert | failing |
  // configured | unknown. The dashboard never depends on OTEL being healthy.
  otel_status: string
}

// Per kit: how often resolves offered it, how often it was fetched, and how
// many of those fetches no recent resolve of the same session or caller had
// offered (selection misses). Kits never offered come back with zeros.
export interface KitSelection {
  kit: string
  offered: number
  fetched: number
  fetched_unoffered: number
}

// The production recall proxy: of the fetches that could be linked to a
// session or caller, the share whose kit a recent resolve offered, and the
// ranks those kits were offered at ("always" for appended always_select kits).
export interface SelectionQuality {
  fetches: number
  linked: number
  offered: number
  missed: number
  recall_proxy: number
  by_rank: Record<string, number>
}

export interface TokenPoint {
  day: string
  resolves: number
  mean_tokens: number
  max_tokens: number
}

export interface ResolveHealth {
  total_calls: number
  engine_mix: Record<string, number>
  clarification_rate: number
  candidates_p50: number
  kits_p50: number
  response_tokens_p50: number
  response_tokens_p95: number
  rerank_mix: Record<string, number>
  rerank_p50_ms: number
  rerank_p95_ms: number
}

export interface ToolLatency {
  tool: string
  calls: number
  errors: number
  p50_ms: number
  p95_ms: number
}

export interface HeatCell {
  x: number
  y: number
  value: number
  count?: number
}

export interface Heatmap {
  kits: string[]
  cells: HeatCell[]
}

export interface CatalogPoint {
  day: string
  total_tokens: number
  always_load_tokens: number
}

export interface DeliveredPoint {
  day: string
  tokens: number
}

export interface CatalogGrowth {
  catalog: CatalogPoint[]
  delivered: DeliveredPoint[]
}

export interface MetricsOverview {
  meta: MetricsMeta
  kit_selection: KitSelection[]
  selection_quality: SelectionQuality
  tokens_timeseries: TokenPoint[]
  resolve_health: ResolveHealth
  tool_latency: ToolLatency[]
  co_occurrence: Heatmap
  structural_overlap: Heatmap
  catalog_growth: CatalogGrowth
}

// Per-kit version-adoption payload (GET /api/kits/{name}/version-adoption).
// Mirrors app/routers/metrics.py::kit_version_adoption. Each bucket maps a UTC
// time label to per-version served counts; `versions` is the union across the
// window, oldest → newest.
export interface VersionAdoptionBucket {
  day: string
  counts: Record<string, number>
}

export interface KitVersionAdoption {
  meta: {
    kit: string
    window: MetricsWindow
    granularity: MetricsGranularity
    generated_at: number
    retention_days: number
    store_enabled: boolean
    available_versions: string[]
  }
  granularity: MetricsGranularity
  versions: string[]
  buckets: VersionAdoptionBucket[]
}
