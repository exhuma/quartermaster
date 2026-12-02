# `.quartermaster.toml` — kit pins in a repository

A coding agent that works in a repository can keep its
[kit version pins](version-pins.md) in a small `.quartermaster.toml` file in the
repo root. It is one way to supply pins, not a requirement: agents without a
workspace get theirs from their system prompt, and the server never reads or
writes this file. The agent reads it with its own file tools and passes the
pins to the tools.

The file suits repositories because the pins sit next to the code they apply
to, travel with forks and remote moves, and need no identity on the server.

A version pin is **not** the
["don't hard-code a kit list in `AGENTS.md`"](downstream-agent-guidance.md)
anti-pattern. A pin does not select kits; it only constrains which *version* a
selected kit resolves to. It stays fully compatible with per-task `resolve_kits`.

## Schema

```toml
# .quartermaster.toml — which major version of each kit this repo follows.
# Managed by your coding agent via Quartermaster. The server never writes this.
schema = 1

# Optional, generated once and then left alone. A stable label used only for
# Quartermaster's version-adoption telemetry — NOT a lookup key, so losing it
# costs only a grouping label, never a pin.
project_id = "qm_<random>"

[kits]
# Only kits with more than one major need an entry. Single-version kits: nothing.
module-auth-oidc = "v2"
```

`schema`
: File-format version (currently `1`).

`project_id`
: Optional stable telemetry label; generated once, never regenerated.

`[kits]`
: Per-kit major pin, `<kit-name> = "v<N>"`.

## How agents use it

1. **At task start**, read `.quartermaster.toml` and collect its `[kits]` map.
2. **Pass it to the tools**: `resolve_kits(task="…", pins={…}, project_id="…")`,
   or `get_kit_outline(name, pin="…")` / `get_kit(name, pin="…")`.
3. **On a `version_advisory`** (returned when a multi-version kit is served
   below its latest major without a pin), surface the breaking changes, ask the
   user whether to stay or upgrade, then write the chosen major back to
   `[kits]`. This makes the decision a one-time cost.

The server ships this workflow as the `quartermaster_pin_file` prompt
(`list_prompts` → `get_prompt`). See [Kit version pins](version-pins.md) for how
these pins combine with the server's pin profiles and unpinned policy.
