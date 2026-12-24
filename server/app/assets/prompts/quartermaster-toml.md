Remember the Quartermaster kits this repository holds at a chosen major version,
so future agents apply the same one. Kits without an entry follow the newest.

Quartermaster never writes to your repo and never stores per-project state.
Pins are arguments you pass on each call; in a repository, keep them in a small
`.quartermaster.toml` file in the repo root, which YOU (the coding agent) read
and write with your own file tools. (Agents without a repository get their pins
from their system prompt instead and pass them the same way.)

## File schema

```toml
# .quartermaster.toml — kits this repo holds at a chosen major version.
# Managed by your coding agent via Quartermaster. The server never writes this.
schema = 1

# Optional, generated once and then left alone. A stable label used only for
# Quartermaster's version-adoption telemetry — it is NOT a lookup key, so
# losing it costs only a grouping label, never a pin.
project_id = "qm_<random>"

[kits]
# Only kits held at a chosen major need an entry.
module-auth-oidc = "v2"
```

## Workflow

1. **At task start**, read `.quartermaster.toml` if it exists. Collect its
   `[kits]` table into a pins map and note its `project_id`.
2. **Pass what you read** to the tools:
   - `resolve_kits(task="…", pins={…}, project_id="…")`
   - `get_kit(name, pin="v2", project_id="…")`
   A pinned kit is served at that major.
3. **Pin only when the user asks.** Without a pin you get the major the
   server's policy picks, normally the newest, so most kits need no entry.
   When a kit has a newer major, the response's `version_report` says how to
   mention it once, after the work. When the user then names a version to use:
   - set `[kits].<name> = "v<N>"` and pass it from then on;
   - if it differs from the major you worked with, call
     `compare_kit_versions` and say what changes for the code.
4. **Generate `project_id` once** if it is absent and you are creating or
   updating the file: a short opaque string (e.g. `qm_` + a random token).
   Never regenerate it if it already exists.

## Rules

- A version pin is not a hard-coded kit *list* — it does not select kits, it
  only constrains which version a selected kit resolves to. It is fully
  compatible with per-task `resolve_kits`.
- Keep entries only for kits the user chose a version for; prune stale
  entries for kits that were removed.
- If a pin references a version that no longer exists, Quartermaster falls back
  to its unpinned policy and says so in the kit's `version_note` — mention it
  after the work and correct the pin.
