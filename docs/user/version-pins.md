# Kit version pins

A kit can have more than one major version, such as `v1` and `v2`.
A **pin** keeps an agent on one major of a kit.
Without a pin, an agent gets the newest major.
Most agents need no pin.

A pin does not select kits.
It only sets which major the agent gets if a kit matches the task.
A kit with one major needs no pin.

- To pin kits for an agent or a repository, read
  [Pin kits for your agent](#pin-kits-for-your-agent).
- To pin kits for many callers on the server, read
  [For operators](#for-operators).

## Pin kits for your agent

The agent passes its pins with every call.
The server does not keep them:

```text
resolve_kits(task="…", pins={"module-auth-oidc": "v2"})
get_kit(name="module-auth-oidc", pin="v2")
```

Tell the agent which pins to pass:

- **An agent that works in a repository** reads them from a
  [`.quartermaster.toml`](quartermaster-toml.md) file in the root of the
  repository.
- **An agent without a repository**, such as an assistant or a chat agent, gets
  them from its system prompt:

  ```text
  When you call Quartermaster, always pass
  pins={"module-auth-oidc": "v2", "module-fastapi": "v1"}.
  ```

A pin can use the full name of a kit, such as `"design/colours"`.
If two spaces of the user have a kit of this name, only the full name works.

### What the user sees

If the agent used an older major and a newer one exists, the agent says so.
It writes one short note at the end of its work, once in each conversation:

> Used `module-auth-oidc` v1; v2 is available. To switch, say: use
> `module-auth-oidc` v2.

The agent does not wait for an answer.
It works with the major that it got.
In a repository, it saves your answer as a pin in `.quartermaster.toml`.
An agent without a repository cannot save a pin.
Its author changes the system prompt instead.

In the response of `resolve_kits`, `version_note` of the kit contains the fact.
`version_report` tells the agent what to do with it.

## Which version the server gives

If your space [holds a kit of another space](spaces.md#hold-a-version) at a
major, your agent gets this major only.
No rule below can select another one, because the managers of the space decide
what reaches its people.
A pin to another major then has no effect, and `version_note` says so.

For each kit, the first rule that applies decides:

1. The `version` argument of `get_kit`.
2. The pin that the caller passes.
3. The pin in the first [pin profile](#pin-profiles) that matches the caller.
4. The rule for kits without a pin.
   This is `unpinned` of the matching profile, or else `QM_UNPINNED_POLICY`.

If a pinned major is not available, the server ignores the pin and uses the next
rule.
`version_note` then names the pin that did not work.

An operator can also set a lowest major with `min_version`.
It applies only to rule 4, not to pins.

## For operators

An operator can decide which major callers get, without a change to any agent.
[Configuration](../operator/configuration.md) lists all settings and their
defaults.

### Pin profiles

A pin profile sets pins for callers that have a given claim in their access
token.
An example is every agent of one platform.

1. Write the profiles into a TOML file:

   ```toml
   [[profiles]]
   name = "assistant-platform"
   match = { claim = "azp", value = "assistant-platform" }
   unpinned = "earliest"

   [profiles.pins]
   module-fastapi = "v2"

   [[profiles]]
   name = "team-a"
   match = { claim = "groups", value = "team-a" }

   [profiles.pins]
   module-auth-oidc = "v1"
   ```

2. Set `QM_PIN_PROFILES_FILE` to the path of the file.
3. Restart the server.

`name`
: The name of the profile.
  Each name can occur only once.

`match`
: The claim and the value that a caller must have.
  `azp` is the client that the token was issued to.
  If the claim is a list, such as `groups`, one entry must have the value.

`unpinned`
: Optional.
  `latest` gives the newest major of kits without a pin, `earliest` the oldest.
  If it is missing, `QM_UNPINNED_POLICY` applies.

`pins`
: One major for each kit, in the form `"v<N>"`.
  Put a full name in quotes: `"design/colours" = "v2"`.
  A name without a space counts for the kits of this name in all spaces.

The server uses the first profile that matches and ignores the others.
The pins of the caller come before the pins of a profile.

:::{important}
A profile that matches `azp` or `groups` does not apply to a caller with an app
token.
Only a token of the identity provider has claims.
:::

If the file is missing or not valid, the server does not start.
The message names the file.

### Lowest and deprecated versions

The version policy file sets limits for single kits.
Set `QM_VERSION_POLICY_FILE` to its path:

```toml
[kits.module-auth-oidc]
min_version = "v2"
deprecated = ["v1"]
```

A name without a space counts for the kits of this name in all spaces.
For one space, use the full name: `[kits."design/colours"]`.

`min_version`
: The lowest major that a caller without a pin gets.

`deprecated`
: Majors that agents do not recommend to users.
  If a caller gets one, `version_note` says so.

If the file is missing, the server uses no limits and does not report an error.

### See which versions agents use

Open a kit in the web UI and select *More → Versions and changes*.
The chart *Use of each version, last 30 days* shows how often agents got each
major.
It appears for kits with more than one major.
