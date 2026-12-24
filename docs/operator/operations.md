# Operations manual

How to run the Quartermaster container in production: image, ports,
environment variables, the volume **mounts** that matter, and a staged
rollout of the server-side inference for `resolve_kits` — **local embeddings
first, then an external LLM**.

For the authoritative, exhaustive list of every setting see the
[Configuration reference](https://github.com/exhuma/quartermaster/blob/main/README.md#configuration-reference). This document is
the operational view: what to mount, what to set, and how to verify.

---

## 1. What you are running

- A single image: the FastAPI + FastMCP server **plus** the built web UI.
  Pull `ghcr.io/exhuma/quartermaster` — track a channel
  (`:stable`/`:beta`/`:alpha`) or pin an immutable version.
- Listens on **port 8000** (HTTP). Put TLS in front of it (Traefik, nginx,
  a cloud LB). **Auth terminates inside the app** (OIDC access tokens), not at the
  proxy — the proxy only needs to terminate TLS and route the host.
- The **kit catalog is not baked into the image.** You supply it at runtime
  as a mount (see §3).
- Runs as a non-root user (`appuser`, uid 1001). Everything it writes lives
  under `/data`, which must be writable by that uid.

Health probes (all unauthenticated):

| Path | Meaning |
|---|---|
| `GET /livez` (alias `GET /health`) | process is up |
| `GET /readyz` | the kit catalog is present and loadable |
| `GET /healthz` | full health, including whether the identity provider is reachable |

The MCP endpoint is served (authenticated) at `/kits/mcp`.

The request pipeline: TLS terminates at your proxy, then **authentication
terminates inside the app** — a User-Agent registration gate followed by the
JWT/app-token middleware — before any request reaches a data surface. The web
UI shell, `/config.js`, and the health probes stay public so the SPA can load
and authenticate itself.

```mermaid
flowchart TB
  client([Coding agent / browser])
  proxy[TLS proxy: Traefik / nginx / LB]
  client -->|HTTPS| proxy
  proxy -->|"HTTP :8000 (data surfaces)"| ua

  ua[User-Agent gate] --> jwt[JWT / app-token auth]
  jwt -->|token valid| api[REST API &nbsp;/api]
  jwt -->|token valid| mcp[MCP mount &nbsp;/kits/mcp]
  jwt -->|Basic + app token| dav[WebDAV &nbsp;/dav]
  jwt -->|401 / 403| reject[Rejected]

  proxy -->|"no auth"| public[SPA shell · /config.js · /livez /readyz /healthz]

  classDef gate fill:#E69F00,color:#000,stroke:#000,stroke-width:2px;
  classDef protected fill:#0072B2,color:#fff,stroke:#000;
  classDef open fill:#009E73,color:#fff,stroke:#000;
  classDef stop fill:#D55E00,color:#fff,stroke:#000;
  class ua,jwt gate
  class api,mcp,dav protected
  class public open
  class reject stop
```

:::{note}
Setting `QM_AUTH_DISABLED=true` removes both gate stages — every caller is one
local user with all rights. See [Running without
authentication](#running-without-authentication-trusted-environments-only).
:::

---

## 2. Required environment variables

These four are mandatory; the server will not start without them:

| Variable | Example | Notes |
|---|---|---|
| `QM_OIDC_ISSUER` | `https://auth.example.com/realms/company` | Issuer URL of your identity provider. See [Authentication](authentication.md) for Keycloak and Entra. Optional when `QM_AUTH_DISABLED=true`. |
| `QM_OIDC_AUDIENCE` | `quartermaster` | Value the `aud` claim of access tokens must contain. Optional when `QM_AUTH_DISABLED=true`. |
| `QM_RESOURCE_BASE_URL` | `https://qm.example.com` | Public origin (scheme + host) as the browser/agent reaches it. Drives OAuth metadata and SPA redirect URIs. Required even in auth-less mode. |
| `QM_KITS_ROOT` | `/data/kits` | Path to the mounted catalog. Defaulted to `/data/kits` **in the image**, so in practice you only mount the volume. |

Everything else is optional and has a safe default. The inference settings
are covered in §4–§5.

### Running without authentication (trusted environments only)

For a laptop, a locked-down internal network, or plain day-to-day feature
development, standing up an identity provider is friction you may not want. Set
**`QM_AUTH_DISABLED=true`** to run **fully auth-less**:

- The JWT auth middleware and the User-Agent registration gate are **not
  installed** — every `/api`, `/kits`, and `/dav` request is accepted with no
  token and no client registration.
- Every caller is the same local user (subject `local`) with **every role**:
  admin, editor and all teams. The web UI, the API and WebDAV can change
  everything.
- The OIDC discovery routes (`/.well-known/oauth-*`) are not served, and the
  web UI skips the login flow entirely (it loads straight to the catalog).
- `QM_OIDC_ISSUER` / `QM_OIDC_AUDIENCE` become optional; the server logs a
  loud `AUTH DISABLED` warning at startup.

```bash
docker run -d --name quartermaster -p 8000:8000 \
  -e QM_AUTH_DISABLED=true \
  -e QM_RESOURCE_BASE_URL=http://localhost:8000 \
  -v qm-data:/data \
  -v /srv/kit-catalog:/data/kits \
  ghcr.io/exhuma/quartermaster:stable
```

:::{danger}
**Never set `QM_AUTH_DISABLED` in a production or internet-exposed
deployment.** It turns off *all* authentication and authorization; anyone who
can reach the port can read and change everything. This is distinct from the dev-auth
*bypass* (`QM_DEV_AUTH_ENABLED`), which keeps auth on but lets you mint local
HS256 tokens to exercise the real auth path.
:::

---

## 3. Mounts (the important part)

The image keeps **all mutable state under `/data`**. Mount what you need to
persist; `/data` itself must be writable by uid 1001.

| Container path | What it is | Persist? | Default |
|---|---|---|---|
| `/data/kits` | **The kit catalog.** Bind-mount your own (possibly private) catalog checkout here. Writes via the `/dav` WebDAV endpoint land here and are visible to the MCP immediately — no restart. | **Required** | `QM_KITS_ROOT=/data/kits` |
| `/data/prompts` | Optional shared prompts catalog (see §3a). Unlike `/data/kits`, nothing needs to be mounted here at all — omitting it just means there is no shared/team prompt library, not a broken deployment. | Optional | `QM_PROMPTS_ROOT` unset |
| `/data/private-prompts` | Per-owner private prompt overlay (used even when no shared prompts catalog is mounted). Recommended once users start authoring personal prompts, so they persist across upgrades. | Recommended | `QM_PRIVATE_PROMPTS_ROOT=server/var/private-prompts` (dev); point at a writable `/data` path in production |
| `/data/private-kits` | Private kits of the users. The default lies inside the container: without this setting and a mounted `/data`, private kits are lost when the container is recreated. Users are kept apart by the server, but the files are plain text: whoever can read the disk can read them. | Recommended | Set `QM_PRIVATE_KITS_ROOT=/data/private-kits` |
| `/data/layers.toml` | Optional. Declares several kit folders and the teams, for `QM_KIT_LAYERS_FILE`. Mount every folder it names. See [Kit layers](kit-layers.md) and [Roles and teams](teams.md). | Optional | unset |
| `/data/client_registry.json` | Registered non-browser client User-Agents. | Recommended | `QM_CLIENT_REGISTRY_PATH` |
| `/data/app_tokens.json` | App tokens (hashed) and the roles their owners had at the latest sign-in. | Recommended (if you use app tokens) | `QM_APP_TOKENS_PATH` |
| `/data/logging.toml` | Optional `dictConfig` logging file, if you set `QM_LOG_CONFIG`. | Optional | unset |
| `/data/pin-profiles.toml`, `/data/version-policy.toml`, `/data/known-tools.txt`, `/data/mcp-instructions.md` | Optional configuration files for `QM_PIN_PROFILES_FILE`, `QM_VERSION_POLICY_FILE`, `QM_KNOWN_TOOLS_FILE` and `QM_MCP_INSTRUCTIONS_FILE`. Read at startup: restart after an edit. A missing or malformed file stops startup. Any path inside the container works; a read-only bind mount is enough. | Optional | unset |

A simple, durable layout is to mount **one named volume at `/data`** (so the
catalog and the small JSON state files persist together) and, if your catalog
lives elsewhere, bind-mount it over `/data/kits`:

```bash
docker volume create qm-data
docker run -d --name quartermaster -p 8000:8000 \
  -e QM_OIDC_ISSUER=https://auth.example.com/realms/company \
  -e QM_OIDC_AUDIENCE=quartermaster \
  -e QM_RESOURCE_BASE_URL=https://qm.example.com \
  -v qm-data:/data \
  -v /srv/kit-catalog:/data/kits \
  ghcr.io/exhuma/quartermaster:stable
```

:::{note}
The bind-mount over `/data/kits` shadows that subpath of the named volume —
intentional, so your catalog is managed separately from generated state.
Ensure both are writable by uid 1001 (`chown -R 1001:1001 /srv/kit-catalog`
for the bind mount).
:::

### 3a. The prompts catalog (optional)

Unlike the kit catalog, **no prompt source is required at all.** Leave both
`QM_PROMPTS_ROOT` and `QM_PROMPT_LAYERS_FILE` unset and the instance still
serves each user's private-overlay prompts (`/data/private-prompts` above) —
only configure a shared root or layers file if you want a team-wide prompt
library.

| Variable | Purpose |
|---|---|
| `QM_PROMPTS_ROOT` | Single shared prompts root, mirrors `QM_KITS_ROOT`. |
| `QM_PROMPT_LAYERS_FILE` | TOML file of ordered named prompt layers, same `[[layer]]` shape as `QM_KIT_LAYERS_FILE` — see [Kit layers](kit-layers.md) for the format. Takes precedence over `QM_PROMPTS_ROOT` when both are set. |
| `QM_PRIVATE_PROMPTS_ROOT` | Per-owner private prompt overlay (see the mounts table above). |

When `QM_PROMPT_LAYERS_FILE` is set, at least one layer must still be
writable (same startup rule as kits) — but this requirement does **not**
apply when it is left unset, since the zero-layer state is itself valid for
prompts.

---

## 4. Stage 1 — retrieval with local embeddings

`resolve_kits` selects kits by retrieving them on their descriptions: BM25
keyword search and a **local embedding model**, fused by reciprocal rank. No
external services, fully self-hosted. It is on by default and needs no setup —
the model is baked into the image. Without embeddings, selection runs on BM25
only.

:::{important}
The published image bakes in the embedding model, so first use needs no
network egress and no writable cache volume. An older image that predates this
feature silently degrades to BM25 only — pull a version that ships it
(this feature version or newer).
:::

### Settings

| Variable | Default | Set it if… |
|---|---|---|
| `QM_EMBEDDINGS_ENABLED` | `true` | leave as-is to use embeddings; `false` selects on BM25 only. |
| `QM_EMBEDDINGS_MODEL` | `BAAI/bge-small-en-v1.5` | you want a different `fastembed`-supported model. |
| `QM_EMBEDDINGS_CACHE_DIR` | `/app/embeddings` | you relocate the baked model / kit-document embedding cache. Keep it off the `/data` volume — a bind mount there masks the baked model. |
| `QM_EMBEDDINGS_MIN_SCORE` | `0.30` | tune which on-demand sections are offered. |
| `QM_SELECTION_MIN_SCORE` | `0.55` | you change the embedding model, or want to turn the check off (`0`). See [Weak matches](#weak-matches). |

No LLM variables are set, so selection is **BM25 + embeddings**.

(weak-matches)=
#### Weak matches

When even the best kit is less similar to the task than
`QM_SELECTION_MIN_SCORE`, probably no kit applies. `resolve_kits` then lists
the kits without inlining any and reports `confidence: "low"`, and the agent
judges from the descriptions. Nobody is asked a question.

- **The value belongs to the embedding model.** `0.55` suits the default
  model. Choose a new value when you change `QM_EMBEDDINGS_MODEL`.
- **Other languages are flagged more often.** This happens when people write
  in another language than the kit descriptions. An LLM rerank or a
  multilingual embedding model helps.
- **An LLM decides instead of the score** when one is configured and answers.

### Run

```bash
docker run -d --name quartermaster -p 8000:8000 \
  -e QM_OIDC_ISSUER=https://auth.example.com/realms/company \
  -e QM_OIDC_AUDIENCE=quartermaster \
  -e QM_RESOURCE_BASE_URL=https://qm.example.com \
  -v qm-data:/data \
  -v /srv/kit-catalog:/data/kits \
  ghcr.io/exhuma/quartermaster:stable
# embeddings are on by default; the model is baked into the image, so the first
# resolve_kits call needs no download and no extra mount.
```

### Verify it is using embeddings

Call `resolve_kits` from an authenticated MCP client (your coding agent, or
VS Code once OAuth discovery has run) with a task like *"add a FastAPI REST
endpoint"* and with `include_diagnostics=true` and inspect the response: the
top-level **`engine`** field reports how the kits were retrieved.

```text
{
  "engine": "hybrid",             // <- local embeddings are active
  "kits": [ { "name": "...", "description": "…", "skill": "skill://v1/…/SKILL.md", "always_load_markdown": "…" } ]
}
```

Operational signals:

- The model is baked into the image at `/app/embeddings/models/`; no download
  happens at runtime, so this works on air-gapped hosts out of the box.
- `engine: "bm25"` instead of `"hybrid"` means embeddings did **not** run:
  they are disabled, the dependency is missing, or the startup warmup has not
  finished yet. Check the logs for `embeddings unavailable, degrading: …` and
  `embedding retrieval failed, BM25 only: …` (the latter names the underlying
  exception — e.g. a relocated `QM_EMBEDDINGS_CACHE_DIR` that no longer
  contains the baked model, or an unwritable cache dir). The server still
  works, but you are not getting semantic matching.

:::{admonition} No cold start
:class: note

The embedding model ships inside the image, so the first
`resolve_kits` after a fresh deploy only pays the in-process model *load*, not
a download. Do not point `QM_EMBEDDINGS_CACHE_DIR` at the `/data` volume — a
bind mount there masks the baked model and reintroduces a download.

That model *load* still costs a few seconds, and the server pays it **during
startup** — it warms the model before reporting ready, so no user request eats
the delay. Expect the container to sit briefly between the
`warming embedding model at startup; this may take a while…` log line and the
`embedding model warmed at startup` line that confirms it finished; that gap
is normal, not a stuck boot.
:::

### The context of a task and domains

Agents tell `resolve_kits` what the work is about (`context`).
A catalog can say which kits are made for which field, its
[domains](../user/authoring-kits.md#domains-kits-for-different-fields).
Kits made only for fields that the context does not fit are left out.
Kits without a domain always stay, and without a context nothing is left out.

How the server compares them:

1. It measures how close the context is to the description of every domain, and
   to 18 fixed everyday fields such as cooking, travel or law.
2. A domain fits when the context is about as close to it as to the closest
   everyday field, and not much further away than the closest domain.
3. When it fits only just, or another domain is much closer, the kits stay, but
   none is sent with its content.
   The agent is told to judge whether they apply.

`QM_DOMAIN_MIN_SCORE`
: Optional, default `-0.08`.
  How much closer the context must be to the domain than to the closest
  everyday field.
  The value is a difference of two similarities, so it may be negative.
  Lower it when kits are left out that people need; a lower value leaves out
  less.

`QM_DOMAIN_MAX_GAP`
: Optional, default `0.08`, at least `0`.
  How much further away than the closest domain another domain may be and still
  fit clearly.
  Beyond that, its kits stay for the agent to judge when the context reaches
  `QM_DOMAIN_SURE_SCORE`, and are left out when it does not.

`QM_DOMAIN_SURE_SCORE`
: Optional, default `0`.
  From which value a domain fits clearly, on the scale of
  `QM_DOMAIN_MIN_SCORE`.
  Raise it when agents get content for the wrong field.
  Lower it when they have to open kits that clearly belong to the work.
  A value not above `QM_DOMAIN_MIN_SCORE` turns the step off: every fit is then
  clear, and domains beyond `QM_DOMAIN_MAX_GAP` are left out.

The three values belong to the embedding model.
Choose new ones when you change `QM_EMBEDDINGS_MODEL`;
[Evaluating kits](../user/evaluating-kits.md#cases-with-a-context) shows how to
measure them.

:::{important}
The comparison needs the embeddings.
Without them (`QM_EMBEDDINGS_ENABLED=false`, a missing model, or a warmup that
has not finished) **nothing is left out**: agents then get kits of all fields.
:::

**Check:** call `resolve_kits` with a `context` and
`include_diagnostics=true`.
In the diagnostics, `context_filter` is `applied`, and `domains` lists the
domains that fit.
`skipped` means that the embeddings were not ready.

The context is never logged or stored.
With an LLM configured (stage 2), it is sent to the LLM together with the task.

---

## 5. Stage 2 — add an external LLM

Once embeddings are working, add an LLM that **reranks** the retrieved kits.
The top `QM_SELECTION_CANDIDATES` (default `25`, at least the call's `limit`)
kits go to the LLM, which orders them and may drop kits that do not fit the
task. If the LLM times out, errors, or names no candidate, the fused order is
kept — so adding an LLM never makes resolution fail, it only sharpens it.
Section ranking still uses the (cheaper) embedding engine, so a resolve costs
**at most one LLM call**.

The LLM layer is **off** until you set a provider and its required fields.

### Option A — OpenAI-compatible endpoint (Ollama / vLLM / llama.cpp / cloud)

| Variable | Required | Example |
|---|---|---|
| `QM_LLM_PROVIDER` | yes | `openai` |
| `QM_LLM_BASE_URL` | yes | `http://ollama:11434/v1` |
| `QM_LLM_MODEL` | yes | `llama3.1` |
| `QM_LLM_API_KEY` | for cloud | `sk-…` (omit for a local server that needs no key) |
| `QM_LLM_TIMEOUT_SECONDS` | no | `8.0` |

```bash
docker run -d --name quartermaster -p 8000:8000 \
  -e QM_OIDC_ISSUER=https://auth.example.com/realms/company \
  -e QM_OIDC_AUDIENCE=quartermaster \
  -e QM_RESOURCE_BASE_URL=https://qm.example.com \
  -e QM_LLM_PROVIDER=openai \
  -e QM_LLM_BASE_URL=http://ollama:11434/v1 \
  -e QM_LLM_MODEL=llama3.1 \
  -v qm-data:/data \
  -v /srv/kit-catalog:/data/kits \
  ghcr.io/exhuma/quartermaster:stable
```

:::{tip}
If the LLM runs in another container, make sure both are on the same Docker
network so `QM_LLM_BASE_URL` resolves (e.g. `--network my-net` and use the
service name as the host).
:::

### Option B — Anthropic-native

| Variable | Required | Example |
|---|---|---|
| `QM_LLM_PROVIDER` | yes | `anthropic` |
| `QM_LLM_API_KEY` | yes | `sk-ant-…` |
| `QM_LLM_MODEL` | yes | `claude-haiku-4-5-20251001` |
| `QM_LLM_TIMEOUT_SECONDS` | no | `8.0` |

A small, fast model (e.g. Claude Haiku) is the right pick here: reranking
is a short, constrained ordering task, and using a cheap
model keeps the whole point — reducing token spend — intact.

### Verify the LLM is active

Call `resolve_kits` again with `include_diagnostics=true` and check the
`engine` field:

- `engine: "hybrid+rerank"` → the LLM reranked the candidates.
- `engine: "hybrid"` (or `"bm25"`) → the LLM was skipped or fell back.
  Grep the logs for `LLM rerank failed, keeping fused order: …`
  (network/timeout/bad output) or confirm the provider/model variables are all
  set. Resolution still succeeds with the fused order.

---

## 6. Compose

A Compose service behind a Traefik v3 front end looks like the following. The
required and selection variables are the ones tabulated in §2–§5; set them in
your `.env`:

```yaml
services:
  quartermaster:
    # …existing config…
    volumes:
      - /srv/kit-catalog:/data/kits   # your catalog (existing)
      - qm-data:/data                 # persists the small JSON state files
    # Stage 1 needs nothing extra (embeddings on by default; model is baked in).
    # Stage 2: set QM_LLM_* in .env to turn on the LLM rerank.

volumes:
  qm-data:
```

---

## 7. Quick reference: which engine, and why

| `engine` in the response | Meaning | If unexpected, check |
|---|---|---|
| `hybrid` | BM25 and local embeddings, fused | — |
| `hybrid+rerank` | the same, reordered by the LLM | — |
| `bm25` | BM25 only | `QM_EMBEDDINGS_ENABLED`; logs for `embeddings unavailable, degrading`; cache dir writable? startup warmup still running? |
| `bm25+rerank` | BM25 only, reordered by the LLM | as for `bm25` |

The `engine` field appears with `include_diagnostics=true`. The LLM rerank
applies whenever `QM_LLM_PROVIDER` is configured; any failure keeps the
retrieved order. Embeddings are the only layer that can be missing, so a drop
to `bm25` is a visible signal that semantic matching was unavailable.

```mermaid
flowchart TB
  task([Task text]) --> bm25[BM25 keyword search]
  task --> embed{Embeddings<br/>available?}
  embed -->|yes| cosine[Embedding cosine]
  bm25 --> fuse[Reciprocal rank fusion]
  cosine --> fuse
  fuse --> llm{QM_LLM_*<br/>configured?}
  llm -->|yes| rerank[LLM rerank of top candidates]
  llm -->|no| done([Selected kits])
  rerank --> done

  classDef engine fill:#0072B2,color:#fff,stroke:#000;
  classDef floor fill:#009E73,color:#fff,stroke:#000;
  classDef result fill:#E69F00,color:#000,stroke:#000;
  class embed,llm engine
  class bm25,cosine,fuse,rerank floor
  class done result
```

---

## 8. Notes

- **Image size:** the embedding stack (`fastembed` + ONNX runtime + model)
  adds a few hundred MB — far lighter than a torch-based stack. For a
  minimal, BM25-only footprint set `QM_EMBEDDINGS_ENABLED=false`.
- **Determinism:** embedding results are reproducible on identical hardware;
  tiny floating-point differences across CPU microarchitectures can reorder
  near-ties, which a stable tie-break and `QM_EMBEDDINGS_MIN_SCORE` margin
  absorb.
- **Cache invalidation is automatic:** each kit document's embedding is cached
  by a digest of the model id and the document text, so editing a kit
  (including via `/dav`) transparently re-embeds only the changed documents.
  Public kits are cached on disk under `<QM_EMBEDDINGS_CACHE_DIR>/documents/`;
  private kits stay in memory only.
- **Warmup:** at startup the server embeds the public kit documents. Until it
  finishes, selection runs on BM25 only.
- **No outbound calls unless you ask for them:** with `QM_LLM_PROVIDER` unset
  and the model pre-seeded, the server makes no selection-related network
  calls — suitable for air-gapped installs.

---

## 9. Observability (metrics + traces)

Quartermaster can emit OpenTelemetry **metrics and traces** that measure how
much kit content it delivers, which kits/sections get used, and how the catalog
grows over time. Push to any OTLP collector via the standard `OTEL_*` env vars,
or scrape Prometheus via `QM_METRICS_PROMETHEUS_ENABLED` (auth: app-token Basic
by default, or `QM_METRICS_ALLOW_ANONYMOUS` behind network isolation). With
nothing configured the layer is inert.

See **[Observability](observability.md)** for the full metric reference, KPI
recipes (PromQL), a suggested Grafana dashboard, and the trace span tree.
