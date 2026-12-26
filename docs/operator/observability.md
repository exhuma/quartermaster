# Observability

Quartermaster records which kits agents get, which kits they open and how much
text each answer costs.
You can use this data in three ways:

- the [*Metrics* page](#the-metrics-page) of the web UI, which is always on;
- a [Prometheus endpoint](#scrape-with-prometheus);
- the export to an [OpenTelemetry collector](#export-with-opentelemetry), for
  metrics, traces and logs.

[Configuration](configuration.md#metrics-and-traces) lists all settings.

:::{important}
**Personal data.**

- Quartermaster does not record the task and the context in any metric, trace
  or log.
- Metrics contain no user and no conversation.
- Traces contain the id of the MCP session.
- Logs contain user ids and client addresses.
- The database of the *Metrics* page contains the user id and the `project_id`
  of calls that got a kit version.
  Set `QM_VERSION_TELEMETRY_ENABLED=false` to stop this record.
:::

## The Metrics page

The page shows the last 24 hours, 7 days or 30 days.
All signed-in users can open it.
The totals cover all users, but the page names only the kits and domains that
the viewer may see.

:::{figure} /_static/img/metrics-page.png
:alt: The Metrics page of the web UI for the last 7 days. A row of figures is at the top. The cards below show the suggested kits that agents opened, the most suggested kits, the searches over time and what the context left out.
:width: 100%

The *Metrics* page with example data.
:::

The figures at the top:

**Searches**
: The number of `resolve_kits` calls.

**Found no kit**
: The share of searches that ended with an open question.
  These are searches without a matching kit, with an empty task, or without a
  context.
  The server asks for a missing context once per conversation.
  If the share grows, look at **Missed by search** and at the metric
  [`qm.gap.detected`](#searches).

**Opened kits found by search**
: The share of opened kits that a search suggested before.

**Tokens per answer**
: The typical size of an answer.

**Failed calls**
: The number of tool calls that ended with an error.

The cards below them:

**Suggested kits that agents opened**
: How many of the kits that a search only named were opened later.
  See [The share of opened kits](#the-share-of-opened-kits).

**Most suggested kits**
: How often each kit was suggested and opened.

**Never used**
: Kits that were not suggested and not opened.

**Missed by search**
: Kits that agents opened although no search suggested them.
  Their descriptions do not match the tasks.

**Searches over time**
: The number of searches per hour or day.

**What the context left out**
: How many searches had a context, how many of them left out kits, and how many
  agents then asked again with another context.
  A table shows the result for each domain.

**Tool calls**
: Calls, failed calls and duration for each MCP tool.
  *Usual* is the median, *Slow* is the 95th percentile.

The data is in one file on the `/data` volume.
The server deletes data that is older than `QM_METRICS_LOCAL_RETENTION_DAYS`.
For a longer history, use Prometheus or OpenTelemetry.

The same data is available as JSON.
`$APP_TOKEN` is an [app token](authentication.md#app-tokens):

```bash
curl -s -A "Mozilla/5.0" \
  -H "Authorization: Bearer $APP_TOKEN" \
  -H "Accept: application/vnd.instructions+json" \
  "https://qm.example.com/api/metrics/overview?window=7d"
```

`window` is `24h`, `7d` or `30d`.

## How to read the figures

### Suggested and opened kits

A kit is **suggested** when `resolve_kits` names it.
It is **opened** when an agent reads it with `get_kit` or as a skill.

The server connects the two events by the `session_id` of the conversation.
If a call does not have this id, the server uses the MCP session or the user.

- A suggestion counts for 8 hours in a conversation or session, and for 30
  minutes for a user without one.
- If no search suggested the kit in this time, the kit counts as missed by
  search.
- If the server cannot connect a call to a conversation, a session or a user, it
  does not use the call for this figure.
- A restart of the server ends all conversations for this count.

An agent can also know a kit from an earlier conversation or from a link in
another kit.
The true quality of the search is thus a little better than the figure.
Compare the figure with earlier periods, not with a fixed goal.

### The share of opened kits

`resolve_kits` sends the text of one kit and names the others.
The server follows each kit once per conversation.

- **Mandatory kits:** agents must read them in every conversation.
  A high share is the goal.
- **Matching kits:** agents skip those that do not fit.
  No share is good or bad.
  Look at changes, for example after you edit a summary.
- **Kits for a field the context left open:** the agent decides if they apply.

A kit that was not opened is not an error.
The agent possibly decided that it does not fit, or has its text from another
place.

The figure does not count:

- kits that came with their text;
- kits that the agent opened before the suggestion;
- kits of an answer with `confidence` `low`, except mandatory kits.

A range such as "15 to 17 of 42" means that two kits are uncertain.
Calls without a conversation opened them a short time after the same user got
the suggestion.

With `QM_RESOLVE_DEDUP_ENABLED=false`, this figure stays empty.

## Scrape with Prometheus

1. Set `QM_METRICS_PROMETHEUS_ENABLED=true` and create the container again.
2. Create an [app token](authentication.md#app-tokens) in the web UI.
3. Add a job to the configuration of Prometheus:

   ```yaml
   scrape_configs:
     - job_name: quartermaster
       scheme: https
       metrics_path: /metrics
       static_configs:
         - targets: ["qm.example.com"]
       basic_auth:
         username: prometheus
         password: <app-token>
   ```

The server ignores the user name.
The app token stops if its owner does not sign in for a long time.

To scrape without a token, set `QM_METRICS_ALLOW_ANONYMOUS=true` and remove
`basic_auth`.
Before you do this, block `/metrics` at the proxy for all other clients.

**Check:** the answer of this command contains `qm_catalog_kits`:

```bash
curl -s -u "prometheus:$APP_TOKEN" https://qm.example.com/metrics
```

## Export with OpenTelemetry

Set the address of your OTLP collector:

```bash
OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318
```

The server then sends metrics, traces and logs over HTTP with protobuf.
To send only one kind of data, set only its address:

| Data | Variable |
| --- | --- |
| Metrics | `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` |
| Traces | `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` |
| Logs | `OTEL_EXPORTER_OTLP_LOGS_ENDPOINT` |

These variables need the full address, for example
`http://collector:4318/v1/traces`.
`OTEL_SERVICE_NAME` and `OTEL_RESOURCE_ATTRIBUTES` work as in other programs.

**Check:** `/healthz` shows a component for the export.
Its status is `fail` if the collector does not accept the data.

## Metrics

The names below are the OpenTelemetry names.
Prometheus uses other names:

- Dots become underscores: `qm.catalog.kits` is `qm_catalog_kits`.
- Counters get `_total`: `qm_resolve_calls_total`.
- Units are added: `qm_resolve_response_tokens_token`,
  `qm_tool_duration_milliseconds`.
- Histograms get `_bucket`, `_sum` and `_count`.
- An OpenTelemetry collector that writes to Prometheus also adds `_ratio` to
  gauges without a unit.

In the tables, metrics without a unit count things.

### Catalog

These gauges cover the company-wide kits.

| Metric | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `qm.catalog.kits` | gauge | | Kits |
| `qm.catalog.sections` | gauge | | Sections |
| `qm.catalog.total_tokens` | gauge | token | Size of all kits |
| `qm.catalog.always_load_tokens` | gauge | token | Size of the core sections |

### Searches

| Metric | Type | Unit | Meaning |
| --- | --- | --- | --- |
| `qm.resolve.calls` | counter | | `resolve_kits` calls |
| `qm.resolve.response_tokens` | histogram | token | Size of the answer |
| `qm.resolve.kits` | histogram | | Kits per answer |
| `qm.resolve.candidates` | histogram | | Kits before the limit |
| `qm.context.domains` | counter | | Domains compared with a context |
| `qm.rerank.duration` | histogram | ms | Duration of the LLM request |
| `qm.gap.detected` | counter | | Searches without any kit |
| `qm.gap.requested` | counter | | Kit requests from agents |

`qm.gap.detected` is rarely more than zero with the embedding model.
A search with a weak match still names kits.
Use `confidence="low"` to find these searches.

Labels of `qm.resolve.calls`:

`engine`
: `hybrid`, `bm25`, `hybrid+rerank` or `bm25+rerank`.
  See [Kit selection](operations.md#kit-selection).
  `none` for an empty task.

`confidence`
: `low` if no kit matches the task well or the task is empty, else `medium`.

`needs_clarification`
: `true` if the answer contains an open question.

`context_source`
: `agent` if the call had a context, else `none`.

`context_filter`
: `applied` if the server compared the context with the domains.
  `skipped` if the embedding model was not ready.
  `none` if there was no context or no domain.

`asked_again`
: `true` if the agent repeated the search with another context after the first
  one left out kits.

Labels of the other metrics:

`domain` and `outcome` of `qm.context.domains`
: The id of a company-wide domain, or `(other)` for the domains of teams.
  The outcome is `fits`, `unclear` or `left_out`.

`outcome` of `qm.rerank.duration`
: `changed` or `unchanged` for the order of the kits, or `failed`.

### Suggested and opened kits as metrics

| Metric | Type | Labels | Meaning |
| --- | --- | --- | --- |
| `qm.kit.offers` | counter | `kit`, `rank` | Suggested kits |
| `qm.kit.fetches` | counter | `kit`, `via`, `offered_rank` | Opened kits |
| `qm.kit.followups` | counter | `kind`, `event` | Kits per conversation |
| `qm.section.fetches` | counter | `kit`, `section_id`, `via` | Opened sections |

`qm.section.fetches` needs `QM_METRICS_SECTION_LEVEL=true` and covers the
company-wide kits.

`kit`
: The name of a company-wide kit.
  `(team)` stands for all kits of teams, `(private)` for all private kits.

`rank`
: The position in the answer, from `1`.
  `always` for a mandatory kit after the limit.

`via`
: `get_kit`, `resources/read` or `skills/get`.

`offered_rank`
: The `rank` of the suggestion.
  `none` if no search suggested the kit.
  `unlinked` if the server cannot connect the call to a search.

`kind`
: `mandatory`, `matching` or `unsure`, as in
  [The share of opened kits](#the-share-of-opened-kits).

`event`
: `sent` if the kit came with its text, `listed` if the answer only named it.
  A listed kit can later get `opened`, `maybe_opened` or `sent_later`.
  `maybe_opened` is a call without a conversation.

### Tools

| Metric | Type | Unit | Labels |
| --- | --- | --- | --- |
| `qm.tool.calls` | counter | | `tool`, `ok` |
| `qm.tool.duration` | histogram | ms | `tool`, `ok` |

`ok` is `true` or `false`.

### Embedding model

| Metric | Type | Meaning |
| --- | --- | --- |
| `qm.embeddings.ready` | gauge | `1` if the model is ready |
| `qm.embeddings.warmup_docs_total` | gauge | Kit versions to prepare |
| `qm.embeddings.warmup_docs_done` | gauge | Kit versions prepared |
| `qm.embeddings.warmup_thread_niceness` | gauge | Priority of the preparation |

`qm.embeddings.warmup_docs_done` stays `0` until all kits are ready.
`qm.embeddings.warmup_thread_niceness` exists only during the preparation.

## Queries for Prometheus

**Opened kits found by search:**

```promql
sum(increase(qm_kit_fetches_total{offered_rank!~"none|unlinked"}[7d]))
  / sum(increase(qm_kit_fetches_total{offered_rank!="unlinked"}[7d]))
```

**Share of opened kits, by kind:**

```promql
sum by (kind) (increase(qm_kit_followups_total{event="opened"}[7d]))
  / (sum by (kind) (increase(qm_kit_followups_total{event="listed"}[7d]))
     - (sum by (kind) (increase(qm_kit_followups_total{event="sent_later"}[7d]))
        or 0 * sum by (kind) (increase(qm_kit_followups_total{event="listed"}[7d]))))
```

For the upper end of the range, use `event=~"opened|maybe_opened"`.
This result can be a little too high, because a kit can have both events.
Show the number of `listed` kits next to the share.
A share of five kits has little meaning.

**Searches with a context, and the result per domain:**

```promql
sum(increase(qm_resolve_calls_total{context_source="agent"}[7d]))
  / sum(increase(qm_resolve_calls_total[7d]))
```

```promql
sum by (domain, outcome) (increase(qm_context_domains_total[7d]))
```

**Position of the opened kits.**
Many kits at rank 1 mean that the server sends the text of the correct kit:

```promql
sum by (offered_rank) (
  increase(qm_kit_fetches_total{offered_rank!~"none|unlinked"}[7d])
)
```

**Kits that the search misses:**

```promql
sum by (kit) (increase(qm_kit_fetches_total{offered_rank="none"}[30d]))
```

**Suggested and opened, per kit.**
A kit that is not in the first result was never suggested:

```promql
sum by (kit) (increase(qm_kit_offers_total[30d]))
```

```promql
sum by (kit) (increase(qm_kit_fetches_total[30d]))
```

**Size of an answer, 95th percentile:**

```promql
histogram_quantile(0.95,
  sum by (le) (rate(qm_resolve_response_tokens_token_bucket[1h])))
```

**Size of the catalog.**
The answers must stay small when the catalog grows:

```promql
sum(qm_catalog_total_tokens_token)
```

**Searches by engine:**

```promql
sum by (engine) (increase(qm_resolve_calls_total[1d]))
```

**Share of weak matches:**

```promql
sum(increase(qm_resolve_calls_total{confidence="low"}[1d]))
  / sum(increase(qm_resolve_calls_total[1d]))
```

**Result and duration of the LLM requests:**

```promql
sum by (outcome) (increase(qm_rerank_duration_milliseconds_count[1d]))
```

```promql
histogram_quantile(0.95,
  sum by (le) (rate(qm_rerank_duration_milliseconds_bucket[1h])))
```

**Error rate by tool:**

```promql
sum by (tool) (rate(qm_tool_calls_total{ok="false"}[1h]))
  / sum by (tool) (rate(qm_tool_calls_total[1h]))
```

## A dashboard for Grafana

These rows give a good overview:

1. **Search quality:** opened kits found by search, position of the opened kits,
   kits that the search misses.
2. **Kits:** suggested and opened, per kit.
3. **Size:** size of an answer next to the size of the catalog.
4. **Search:** searches by engine, weak matches, LLM requests, kit requests.
5. **Agents:** share of opened kits by kind, results per domain.
6. **Tools:** duration and error rate by tool.

Useful alerts are `qm_embeddings_ready == 0` for more than 15 minutes, and a
high error rate of `resolve_kits`.

## Traces

If a traces address is set, every call of an MCP tool creates one span with the
name `mcp.tool.<tool>`.
It has the attributes `mcp.tool.name` and `mcp.session.id`.

A `resolve_kits` call has two spans below it:

| Span | Work | Attributes |
| --- | --- | --- |
| `resolve.select` | Selection and LLM request | `engine`, `candidates`, `confidence` |
| `resolve.assemble` | Answer with the kit text | `kits` |

If `resolve_kits` is slow, compare the two durations.
