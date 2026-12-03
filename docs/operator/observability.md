# Observability

Quartermaster's job is to offer the kits a task needs, and only those,
keeping client context small. This document covers the metrics and traces that
let you **measure whether it does that in production**: which kits each
`resolve_kits` call offered and at which rank, which kits agents then fetched,
how many tokens a response costs, and how that holds as the catalog grows.

Telemetry is built on **OpenTelemetry**, so you keep the choice of where the
data goes: push to any OTLP collector (and from there to Prometheus, Grafana
Cloud, Honeycomb, Datadog, …) or scrape a Prometheus endpoint directly. With
nothing configured the instrumentation is inert (a no-op meter and tracer) — it
costs effectively nothing and exports nothing.

:::{important}
**Privacy.** No task text is ever recorded. Metric labels and span attributes
carry only counts, latencies, ranks and names drawn from the **catalog
vocabulary** (kit names, section ids) — never client input, and never a caller
or session.
:::

---

## 0. In-app metrics dashboard (local, always-on)

The OpenTelemetry path above only exports when an OTLP endpoint or Prometheus
scrape is configured, and its recording helpers go inert when OTEL is not
initialised. During active development you often want to *see* usage anyway —
even when OTEL is broken or unconfigured. For that, Quartermaster keeps a
small, **always-on local store** that feeds a **Metrics** page in the web UI.

- **Independent of OTEL.** Usage is recorded into a local SQLite database at the
  same call sites as the OTEL helpers, but *not* gated on OTEL being
  initialised. The dashboard reads that store, never the OTLP exporters — so it
  works regardless of OTEL health (it shows the current OTLP state as a badge:
  `exporting` / `configured` / `failing` / `not configured`).
- **Short rolling window.** Only the last `QM_METRICS_LOCAL_RETENTION_DAYS`
  (default **30**) of events are kept; older rows are pruned to bound storage.
  **Long-term history is delegated to OTEL → Grafana** (sections below); this
  store is a capped complement, not a replacement.
- **Survives restarts.** The database lives on the data volume
  (`QM_METRICS_LOCAL_DB_PATH`, default `/data/metrics.db` in the image), so the
  window persists across container restarts.
- **Same privacy rules.** Resolve, offer and fetch rows hold kit names, ranks,
  engine labels, token counts and durations — never task text, and never the
  caller or session (those only key the in-memory offer linking below).

The dashboard answers, with a plain-language "what it shows / how to read it"
caption on every chart:

| Question | Chart |
|---|---|
| Does selection offer what agents fetch? | **Selection quality** — the production recall proxy (share of linked fetches whose kit was offered), the misses (fetched without being offered) and the ranks fetched kits were offered at. |
| Which kits are offered, fetched, or never offered? | **Offered vs fetched per kit**, every catalog kit included (zero bars are kits no resolve offered). |
| How many tokens does a resolve cost? | **Response tokens** time-series (mean and max per bucket). |
| How distinct are kits (overlap vs synergy)? | Two heatmaps — **by description** (Jaccard of the kits' description words, works day one) and **behavioural** (offered together per resolve, `always_select` kits left out). Bright in *both* → redundant; bright behavioural only → complementary. |
| Is the selector healthy? | **Selection health** — engine mix, clarification rate, median candidates and kits per resolve, LLM rerank outcomes and latency. |
| Is the server slow / erroring? | **Tool latency** p50/p95 per tool. |
| Can the catalog grow without bloating context? | **Catalog growth vs response tokens**, catalog-wide. |

### Linking fetches to offers

A *fetch* is a `get_kit` call, a `resources/read` of a skill file or a
`skills/get`. Each `resolve_kits` response is remembered in memory, keyed by
who asked: the MCP session on a session-based (handshake-era) connection, else
the caller's authenticated subject. A fetch links to the newest remembered
response of the same session or caller that offered the kit:

- a session's offers stay linkable for 8 hours, a sessionless caller's for
  30 minutes (one caller may run several agents at once, so only a short
  window is meaningful);
- a linked fetch of an offered kit records the rank it was offered at
  (`always` for an `always_select` kit appended after the limit);
- a linked fetch of a kit no such response offered is a **selection miss**;
- a fetch with neither a session nor an authenticated caller is **unlinked**
  and left out of the recall proxy.

The memory is bounded (2048 sessions or callers, 16 responses each) and lost
on restart; sessions and subjects are never written to the database, exported
or used as metric labels. An agent that already holds a kit from an earlier
conversation, or follows a link in another kit, can fetch it without
an offer: the proxy is a lower bound on recall, best compared over time.

| Variable | Default | Effect |
|---|---|---|
| `QM_METRICS_LOCAL_ENABLED` | `true` | Record usage into the local store. Set false to disable it entirely. |
| `QM_METRICS_LOCAL_DB_PATH` | `server/var/metrics.db` (dev) · `/data/metrics.db` (image) | SQLite file for the rolling window. Put it on the data volume in production. |
| `QM_METRICS_LOCAL_RETENTION_DAYS` | `30` | Days of events kept before pruning. |

The bundle is served read-only at `GET /api/metrics/overview?window=24h|7d|30d`
(authenticated like the rest of `/api`; the window is capped to the retention).

---

## 1. Setup

The published image bundles the telemetry stack (OpenTelemetry + `tiktoken`), so
there is nothing to install — configure the exporters below and metrics and
traces start flowing. On an image built without it the server still runs, but
traces are no-ops, metrics use a no-op meter, and token sizes fall back to a
`bytes / 4` estimate.

### Export to an OTLP collector (push)

Quartermaster honours the **standard `OTEL_*` environment variables** directly —
there is no Quartermaster-specific wrapper for them. Setting an OTLP endpoint is
all it takes to start exporting **both metrics and traces**:

| Variable | Example | Effect |
|---|---|---|
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://collector:4318` | Enables OTLP push for metrics **and** traces (HTTP/protobuf). |
| `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` | `http://collector:4318/v1/traces` | Traces-only endpoint override. |
| `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` | `http://collector:4318/v1/metrics` | Metrics-only endpoint override. |
| `OTEL_SERVICE_NAME` | `quartermaster` | Resource `service.name` (defaults to `quartermaster`). |
| `OTEL_RESOURCE_ATTRIBUTES` | `deployment.environment=prod` | Extra resource attributes. |

Traces are emitted **only** when a traces endpoint is configured; otherwise the
tracer is a no-op.

### Scrape with Prometheus (pull)

| Variable | Default | Effect |
|---|---|---|
| `QM_METRICS_PROMETHEUS_ENABLED` | `false` | Mounts `GET /metrics` in Prometheus exposition format. |
| `QM_METRICS_ALLOW_ANONYMOUS` | `false` | When false, `/metrics` requires app-token Basic auth. |
| `QM_METRICS_SECTION_LEVEL` | `false` | Emits per-section fetch metrics (`qm.section.fetches`). Higher cardinality. |

`/metrics` is **authenticated by default**. Prometheus cannot run an OIDC
browser flow, so it uses **app-token HTTP Basic** — the same per-user app tokens
as `/dav` (mint one via `POST /api/app-tokens` from the web UI). Any username
works; the app token is the password. The token stops working when its owner
no longer signs in (see [App tokens](authentication.md#app-tokens)):

```yaml
scrape_configs:
  - job_name: quartermaster
    metrics_path: /metrics
    static_configs:
      - targets: ["qm.example.com:8000"]
    basic_auth:
      username: prometheus
      password: <app-token>
```

If you would rather isolate `/metrics` at the network layer (bind it to an
internal interface, firewall it, or put reverse-proxy auth in front), set
`QM_METRICS_ALLOW_ANONYMOUS=true` and drop the `basic_auth` block. `/metrics`
is exempt from the User-Agent registration gate (it lives outside `/api`).

### Air-gapped token counting

Size is measured in estimated tokens via `tiktoken`'s `cl100k_base` encoding.
`tiktoken` downloads its BPE vocabulary on first use; on an offline host,
pre-seed it and point `TIKTOKEN_CACHE_DIR` at the cache (the Docker image does
this). If the vocab is unavailable the server logs once and falls back to a
`bytes / 4` estimate — metrics keep flowing, slightly coarser.

---

## 2. Metric reference

Every metric is prefixed `qm.`. In Prometheus, dots become underscores, the
unit is appended (`_milliseconds`, `_token`) and counters/histograms gain the
usual `_total` / `_bucket` / `_sum` / `_count` suffixes (e.g.
`qm_resolve_response_tokens_token_bucket`). An OpenTelemetry Collector that
writes to Prometheus also appends `_ratio` to gauges without a unit (e.g.
`qm_catalog_kits_ratio`).

### Catalog mass — *how big is the catalog getting?*

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `qm.catalog.kits` | gauge | 1 | — | Kits in the catalog. |
| `qm.catalog.sections` | gauge | 1 | — | Sections in the catalog. |
| `qm.catalog.total_tokens` | gauge | token | — | Total kit tokens. |
| `qm.catalog.always_load_tokens` | gauge | token | — | Always-load (force-delivered) tokens. |

Gauges are computed
lazily from the catalog and cached by catalog fingerprint, so a scrape recomputes
token counts only when the catalog changes.

### Resolves — *what does a response cost, and how was it made?*

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `qm.resolve.calls` | counter | 1 | `engine`, `confidence`, `needs_clarification` | `resolve_kits` calls. `confidence` is `low` when no kit matches the task well. `engine` is `hybrid` or `bm25`, each optionally `+rerank`, or `none` for an empty task. |
| `qm.resolve.response_tokens` | histogram | token | — | Tokens of the response the client received. |
| `qm.resolve.kits` | histogram | 1 | — | Kits offered per response (including appended `always_select` kits). |
| `qm.resolve.candidates` | histogram | 1 | — | Retrieval candidates before the rerank and the `limit` cut. |
| `qm.rerank.duration` | histogram | ms | `outcome` | LLM rerank latency. `outcome` is `changed` (the order or set changed), `unchanged`, or `failed` (the fused order was kept). |
| `qm.gap.detected` | counter | 1 | — | Resolves that found no kit (a `gap` block). |
| `qm.gap.requested` | counter | 1 | — | Kit-gap requests filed by clients. |

### Offers and fetches — *does selection offer what agents need?*

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `qm.kit.offers` | counter | 1 | `kit`, `rank` | Kits offered by `resolve_kits`. `rank` is the 1-based position, or `always` for an `always_select` kit appended after the limit. |
| `qm.kit.fetches` | counter | 1 | `kit`, `via`, `offered_rank` | Kit fetches. `via` is `get_kit`, `resources/read` or `skills/get`; `offered_rank` is the rank the kit was offered at (see [Linking fetches to offers](#linking-fetches-to-offers)), `none` for a selection miss, `unlinked` when the fetch cannot be attributed. |
| `qm.section.fetches` | counter | 1 | `kit`, `section_id`, `via` | Fetches per section (opt-in via `QM_METRICS_SECTION_LEVEL`). |

Cardinality stays bounded: kit names come from the catalog, ranks from the
`limit` (at most 30), and the other labels are fixed sets.

### Tool latency (every MCP tool)

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `qm.tool.calls` | counter | 1 | `tool`, `ok` | MCP tool invocations. |
| `qm.tool.duration` | histogram | ms | `tool`, `ok` | MCP tool call duration. |

### Embedding warmup — *is the local model ready, and was it ever spiking CPU?*

The background embedding warmup (configured via the `QM_EMBEDDINGS_THREADS`
and `QM_EMBEDDINGS_WARMUP_NICENESS` settings) runs off the startup path on a
dedicated thread; these gauges make its progress and actual OS scheduling
priority observable without shelling into the container.

| Metric | Type | Unit | Labels | Meaning |
|---|---|---|---|---|
| `qm.embeddings.ready` | gauge | 1 | — | `1` once warmup finished and `resolve_kits` can use embeddings; `0` while selection still runs on BM25 only. |
| `qm.embeddings.warmup_docs_total` | gauge | 1 | — | Kit documents to embed this warmup pass (one per public kit major). |
| `qm.embeddings.warmup_docs_done` | gauge | 1 | — | Kit documents embedded so far this pass. |
| `qm.embeddings.warmup_thread_niceness` | gauge | 1 | — | The warmup thread's OS niceness, read back live via `getpriority`; absent before warmup starts. Lets you confirm `QM_EMBEDDINGS_WARMUP_NICENESS` actually took effect — a process viewer like `htop` only shows this if it's configured to display individual threads, not just the main process row. |

```promql
# Warmup progress (0-1); stays at 1 once ready
qm_embeddings_warmup_docs_done / qm_embeddings_warmup_docs_total
```

---

## 3. KPI recipes (PromQL)

**Production recall proxy** — of the fetches that could be attributed, the
share whose kit a recent resolve offered:

```promql
sum(increase(qm_kit_fetches_total{offered_rank!~"none|unlinked"}[7d]))
  / sum(increase(qm_kit_fetches_total{offered_rank!="unlinked"}[7d]))
```

**At which rank are fetched kits offered?** — mass at rank 1 means the
inlined top kit is the right one; a long tail means a smaller `limit` would
lose kits agents use:

```promql
sum by (offered_rank) (increase(qm_kit_fetches_total{offered_rank!~"none|unlinked"}[7d]))
```

**Selection misses per kit** — kits agents fetch without being offered: their
descriptions do not match the tasks they serve:

```promql
sum by (kit) (increase(qm_kit_fetches_total{offered_rank="none"}[30d]))
```

**Offered but never fetched / never offered** — compare offers and fetches per
kit over a long window; a kit missing from the offers entirely is never
selected (the dashboard lists such kits with zero bars):

```promql
sum by (kit) (increase(qm_kit_offers_total[30d]))
sum by (kit) (increase(qm_kit_fetches_total[30d]))
```

**Response size** — the context a resolve costs:

```promql
histogram_quantile(0.95, sum by (le) (rate(qm_resolve_response_tokens_token_bucket[1h])))
```

**Flattening** — catalog mass can climb while response tokens stay flat:

```promql
sum(qm_catalog_total_tokens_token)
histogram_quantile(0.5, sum by (le) (rate(qm_resolve_response_tokens_token_bucket[1d])))
```

**Selection health at a glance:**

```promql
sum by (engine) (increase(qm_resolve_calls_total[1d]))                     # engine mix
sum(increase(qm_resolve_calls_total{confidence="low"}[1d]))
  / sum(increase(qm_resolve_calls_total[1d]))                              # weak-match rate
sum(increase(qm_resolve_calls_total{needs_clarification="true"}[1d]))
  / sum(increase(qm_resolve_calls_total[1d]))                              # clarification rate
sum by (outcome) (increase(qm_rerank_duration_milliseconds_count[1d]))                  # rerank outcomes
histogram_quantile(0.95, sum by (le) (rate(qm_rerank_duration_milliseconds_bucket[1h]))) # rerank p95
rate(qm_gap_requested_total[1d])
```

---

## 4. Suggested Grafana dashboard

One board, five rows:

1. **Selection quality** — the recall proxy as a single stat and over time,
   fetches by `offered_rank`, and selection misses by kit.
2. **Offers and fetches per kit** — a table of `qm.kit.offers` and
   `qm.kit.fetches` by `kit`, sorted ascending to surface kits never offered
   or never fetched.
3. **Response cost and catalog growth** — `qm.resolve.response_tokens`
   p50/p95 against `qm.catalog.total_tokens`. *This row tells the flattening
   story.*
4. **Selection health** — engine mix, weak-match and clarification rate, candidates and kits
   per resolve, rerank outcomes and p95 latency, gap-request rate.
5. **Tool latency** — `qm.tool.duration` p50/p95 by `tool`, and an error rate
   from `qm.tool.calls{ok="false"}`.

A starter dashboard JSON can be committed here as a follow-up.

---

## 5. Traces

When a traces endpoint is configured, each `resolve_kits` call is a span tree —
one parent span over the two pipeline stages, which run in order:

```mermaid
flowchart TB
  parent["mcp.tool.resolve_kits<br/>attrs: mcp.tool.name · mcp.session.id"]
  parent --> select["resolve.select<br/>attrs: engine · candidates · confidence"]
  parent --> assemble["resolve.assemble<br/>attrs: kits"]
  select -.->|then| assemble

  classDef parent fill:#E69F00,color:#000,stroke:#000;
  classDef child fill:#0072B2,color:#fff,stroke:#000;
  class parent parent
  class select,assemble child
```

The outer `mcp.tool.*` span wraps **every** MCP tool (so `get_kit`,
`search_kit_content`, etc. are traced too) and carries the per-tool duration. Useful
investigations:

- **"Why does kit X always get selected?"** — inspect `resolve.select`
  attributes, or call `resolve_kits` with `include_diagnostics=true` for
  per-kit retrieval reasons.
- **"Where is resolve latency going?"** — compare the durations of
  `resolve.select` (retrieval and rerank) and `resolve.assemble`.

As with metrics, no task text appears on any span.
