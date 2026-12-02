# Kit version pins

Quartermaster serves **versioned** instruction kits. When a kit ships a breaking
change it gains a new major (`v2`) and both versions coexist in the catalog. A
**pin** says which major of a kit an agent follows, so it keeps applying the
same conventions after a newer major appears.

Pinning belongs to whoever writes the agent's prompt. Quartermaster never
records a caller's choice; it only serves the version it is asked for.

## Where pins come from

The agent passes its pins on every call: `resolve_kits(task="…", pins={…})`, or
`get_kit_outline(name, pin="…")` / `get_kit(name, pin="…")`. Where the agent
gets them depends on the agent:

- **An agent without a workspace** (an assistant on a platform, a chat agent)
  gets its pins from its system prompt, written by the agent's author:

  ```text
  When you call Quartermaster, always pass
  pins={"module-auth-oidc": "v2", "module-fastapi": "v1"}.
  ```

- **A coding agent working in a repository** can keep the pins in a
  [`.quartermaster.toml`](quartermaster-toml.md) file in the repo root, read it
  at task start and pass what it finds.

- **The server operator** can pin kits for a whole class of callers with
  [pin profiles](#pin-profiles), without touching any prompt.

A pin does not select kits; it only constrains which *version* a selected kit
resolves to, so it stays compatible with per-task `resolve_kits`. Kits with a
single major need no pin.

## Which version is served

For each kit, the first rule that applies decides:

1. An explicit `version` argument.
2. The caller's pin (`pins` entry or `pin` argument).
3. The pin of the first pin profile that matches the caller.
4. The unpinned policy: the matching profile's `unpinned` setting, else the
   deployment default (`QM_UNPINNED_POLICY`). `earliest` serves the oldest
   major, `latest` the newest.

A pin to a major that no longer exists falls through to the unpinned policy
with a `pin-invalid` advisory, so a stale pin never breaks a call. An operator's
`min_version` floor (`QM_VERSION_POLICY_FILE`) then lifts an unpinned pick to at
least that major; pins are served as they are.

Moving to a newer major is always a deliberate step: a changed pin, or a policy
of `latest`.

## The version advisory

When a multi-version kit is served below its latest major without a pin, the
response carries a `version_advisory`: the served and latest versions, the
newer majors' breaking changes, any operator policy, and a `pin_hint` naming the
arguments to pass. The agent surfaces it, asks the user whether to stay or
upgrade, and records the choice where its pins come from. `get_kit` returns
plain Markdown, so call `get_kit_outline` to see the advisory for a single kit.

## Pin profiles

An operator can set pins on the server for callers identified by a claim of
their access token, for example every agent of one platform. Point
`QM_PIN_PROFILES_FILE` at a TOML file:

```toml
[[profiles]]
name = "assistant-platform"
match = { claim = "azp", value = "assistant-platform" }
unpinned = "latest"            # earliest | latest; omit for QM_UNPINNED_POLICY

[profiles.pins]
module-fastapi = "v2"

[[profiles]]
name = "team-a"
match = { claim = "groups", value = "team-a" }

[profiles.pins]
module-auth-oidc = "v1"
```

- Profiles are checked in file order; the first match applies, the rest are
  ignored.
- `match.claim` names any claim of the caller's validated token (`azp` is the
  client the token was issued to). A list claim such as `groups` or `aud`
  matches when it contains `match.value`. Clients that sign in with the
  `X-Client-Id`/`X-Client-Secret` headers expose their client id as `azp`.
- `pins` maps kit names to majors (`"v<N>"`).
- The file is read at startup. A missing file, invalid TOML, an unknown key, a
  malformed pin or a duplicate profile name stops startup with an error that
  names the file.

Caller pins always win over profile pins, so an agent's author can still hold
a single kit back.

## Operator settings

| Setting | Purpose |
| --- | --- |
| `QM_UNPINNED_POLICY` | `earliest` (default) or `latest`: how a multi-version kit is served when no pin covers it. |
| `QM_PIN_PROFILES_FILE` | Optional TOML file of pin profiles (above). |
| `QM_VERSION_POLICY_FILE` | Optional per-kit `min_version` / `deprecated` majors, surfaced in the advisory; `min_version` also lifts unpinned picks. |
| `QM_VERSION_TELEMETRY_ENABLED` | Record which version each call was served (feeds the adoption chart on the kit page). |

The version policy file looks like this:

```toml
[kits.module-auth-oidc]
min_version = "v2"
deprecated = ["v1"]
```
