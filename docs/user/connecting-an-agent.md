# Connect your agent

Point a coding agent at a running Quartermaster instance so it can load
instruction kits for you. This takes two things, both from whoever runs the
instance:

- the **base URL** of the instance (for example `https://qm.example.com`), and
- a **credential** — either sign-in through the instance's identity provider,
  or a bearer token.

You do not need the Quartermaster source or a local build.

## The MCP endpoint

Kits are served over MCP (streamable HTTP) at:

```text
<base-url>/kits/mcp
```

for example `https://qm.example.com/kits/mcp`. Every request is authenticated —
there is no anonymous access.

## Authenticate

Pick whichever your client supports.

### Option A — sign in automatically (OAuth)

OAuth-aware clients (such as VS Code) discover the identity provider from the
instance and run a browser sign-in for you. Give the client only the MCP
endpoint URL; it handles the rest and refreshes tokens on its own. This is the
smoothest path when your client supports it.

Some identity providers, such as Microsoft Entra ID, need a client id as well.
The **Connect** page of the web UI shows ready-made setup snippets that
include it.

### Option B — a bearer token

Clients that take a static header use a token issued by the instance's identity
provider. Ask your operator for a token (or for the client credentials to
request one), then pass it as an `Authorization` header. For example, with the
Claude Code CLI:

```bash
claude mcp add --transport http quartermaster \
  https://qm.example.com/kits/mcp \
  --header "Authorization: Bearer <token>"
```

## Claude chat

Claude in the browser, in the desktop app and on the phone uses a connector.

1. In Claude, open *Customize > Connectors*, choose *+ Add*, then *Add custom
   connector*.
   Enter the MCP endpoint and sign in.
   In a Team or Enterprise plan, an owner adds it first under *Organization
   settings > Connectors*.
2. If your operator gave you a client id, enter it in the advanced settings of
   the connector.
3. Tell Claude what each chat is about.
   Quartermaster leaves out kits that do not fit the context.
   Without one, a chat about dinner plans also gets the kits for coding.
   Add this to your instructions in Claude (*Settings > Your Claude*, under
   *Instructions*):

   ```text
   When a Quartermaster connector is available, call its resolve_kits tool before you start a task. Describe the task, and pass as context one or two sentences on what this chat is about, who it is for and the field it belongs to. Judge the context from the chat, not from my job. Examples: "Planning meals and shopping for a private household." or "Building a Python web API for a small shop."
   ```

For a Claude project with one topic, put a fixed context in the project
instructions instead:

```text
Context for Quartermaster: Planning meals and shopping for a private household.
```

Claude connects from Anthropic's cloud, so the instance must be reachable from
the internet on port 443.
Ask your operator if signing in fails.

## Verify

Ask the agent to call `resolve_kits` with a short description of the task you
are about to do and, as `context`, what the work is about. A successful response
means the connection and credential are good.

## What happens next

Once connected, kit discovery is meant to be transparent: the agent calls
`resolve_kits` per task and loads the matching guidance without you managing it.
To make that reliable inside a repository, add the short Quartermaster section
(with a `Context:` line) from
[Downstream agent guidance](downstream-agent-guidance.md). To confirm what the
agent actually loaded for a given task, see
[See what Quartermaster did](diagnostics.md).
