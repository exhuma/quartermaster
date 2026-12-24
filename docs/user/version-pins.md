# Kit version pins

Quartermaster serves **versioned** instruction kits. When a kit ships a breaking
change it gains a new major (`v2`) and both versions coexist in the catalog. A
**pin** holds an agent at one major of a kit. Pins are the exception: without
one, an agent gets the newest major.

Pinning belongs to whoever writes the agent's prompt. Quartermaster never
records a caller's choice; it only serves the version it is asked for.

## Where pins come from

The agent passes its pins on every call: `resolve_kits(task="…", pins={…})` or
`get_kit(name, pin="…")`. Where the agent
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
   deployment default (`QM_UNPINNED_POLICY`). `latest` serves the newest
   major, `earliest` the oldest.

A pin to a major that no longer exists falls through to the unpinned policy
and the agent is told, so a stale pin never breaks a call. An operator's
`min_version` floor (`QM_VERSION_POLICY_FILE`) then lifts an unpinned pick to at
least that major; pins are served as they are.

## What the user sees

The agent works with the version it gets and does not ask about it. When it is
done, it adds one short note, once per conversation, for the kits it used that
exist in other versions. The wording follows the version served:

- Newest: "Used `module-auth-oidc` v2, the newest. To stay on the older one,
  say: use `module-auth-oidc` v1."
- Older: "Used `module-auth-oidc` v1; v2 is available. To switch, say: use
  `module-auth-oidc` v2."

In a repository, the agent saves the answer as a pin in
[`.quartermaster.toml`](quartermaster-toml.md), and the note stops for that kit.
An agent without a repository cannot save it, so it leaves out how to switch;
its author sets the pin in the system prompt.

In the `resolve_kits` response, the kit carries the fact as `version_note` and
`version_report` tells the agent what to do with it.

## Pin profiles

An operator can set pins on the server for callers identified by a claim of
their access token, for example every agent of one platform. Point
`QM_PIN_PROFILES_FILE` at a TOML file:

```toml
[[profiles]]
name = "assistant-platform"
match = { claim = "azp", value = "assistant-platform" }
unpinned = "earliest"          # earliest | latest; omit for QM_UNPINNED_POLICY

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
- `pins` maps kit names to majors (`"v<N>"`). A kit of a team may be named
  `"team/name"`, in quotes.
- The file is read at startup. A missing file, invalid TOML, an unknown key, a
  malformed pin or a duplicate profile name stops startup with an error that
  names the file.

Caller pins always win over profile pins, so an agent's author can still hold
a single kit back.

## Operator settings

| Setting | Purpose |
| --- | --- |
| `QM_UNPINNED_POLICY` | `latest` (default) or `earliest`: how a multi-version kit is served when no pin covers it. |
| `QM_PIN_PROFILES_FILE` | Optional TOML file of pin profiles (above). |
| `QM_VERSION_POLICY_FILE` | Optional per-kit `min_version` / `deprecated` majors. Unpinned kits are never served below `min_version`, and agents do not offer majors ruled out here. |
| `QM_VERSION_TELEMETRY_ENABLED` | Record which version each call was served (feeds the adoption chart on the kit page). |

The version policy file looks like this:

```toml
[kits.module-auth-oidc]
min_version = "v2"
deprecated = ["v1"]
```
