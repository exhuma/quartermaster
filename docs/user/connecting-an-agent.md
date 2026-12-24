# Connect your agent

This page tells you how to connect an agent to a Quartermaster server that
somebody already operates.
You do not need the source code.

The *Connect* page of the web UI shows ready-made snippets for each agent.
They contain the address and the client id of your server.
Use that page first.
This page has the same steps, with more detail and with more agents.

:::{figure} /_static/img/connect-page.png
:alt: The Connect page of the web UI. The list on the left has agents, files and access. The page for Claude Code is open, with the command that adds the server and the optional section for AGENTS.md.
:width: 100%

The *Connect* page, open at *Claude Code*.
:::

## What you need

- **The address of the server.**
  The examples use `https://qm.example.com`.
- **An account** at the identity provider that the server uses.
- **A client id**, if your identity provider needs one.
  If your operator set it, the *Connect* page puts it into the snippets.

The MCP endpoint is the address with `/kits/mcp` at the end:

```text
https://qm.example.com/kits/mcp
```

It uses the streamable HTTP transport.

Name the server `quartermaster` in your agent.
The hooks on the *Connect* page find the tools of the server by this name.

## Choose how to sign in

| Way | Use it for |
| --- | --- |
| Sign-in in the browser | Agents that can open a browser |
| App token | Agents that cannot sign in by themselves |
| Token of a service account | Jobs that belong to no person |
| Fixed headers | Agents that can only send fixed headers |

If the operator set `QM_AUTH_DISABLED`, the server accepts every request
without a credential.
Otherwise, the server refuses every request that has none.

### Sign-in in the browser

Give the agent only the address of the MCP endpoint.
The agent finds the identity provider through the server and opens the browser.
Some identity providers also need a client id.

Your operator registers the redirect address of each agent at the identity
provider.
[MCP clients](../operator/authentication.md#mcp-clients) lists these addresses.

(app-token)=
### App token

An app token is a password for one agent.
It acts as you, with the roles that you had at your latest sign-in.

1. Open *Connect → App tokens* in the web UI.
2. Enter what the token is for.
   This text is optional.
3. Select *Create token*.
4. Copy the token.
   The web UI shows it only once.
5. Send it as a header from your agent:

   ```text
   Authorization: Bearer <app-token>
   ```

An app token stops if you do not sign in to Quartermaster for a while.
The default limit is 30 days.
Sign in again, and the token works again.

To end the access of an agent, select *Revoke* beside its token.
The agent loses access immediately.

:::{warning}
Do not commit an app token.
Everybody who has it can act as you.
Keep it in an environment variable or in the secret store of your agent.
:::

### Token of a service account

A job that belongs to no person gets an access token from the identity
provider.
It sends the token in the same `Authorization` header.
[Clients without a browser](../operator/authentication.md#clients-without-a-browser)
shows how to get the token.
The token expires, so the job must get a new one for each run.

## Claude Code

To sign in through the browser:

1. Add the server:

   ```bash
   claude mcp add --transport http quartermaster https://qm.example.com/kits/mcp
   ```

   If your identity provider needs a client id, use this command instead:

   ```bash
   claude mcp add --transport http quartermaster https://qm.example.com/kits/mcp \
     --client-id <client-id> --callback-port 8080
   ```

2. Run `/mcp` in Claude Code to sign in.

The client must allow the redirect address `http://localhost:8080/callback`.

By default, the server is available only in the current project.
Add `--scope user` to use it in all your projects.

On a machine without a browser, use an [app token](#app-token) or the token of a
service account:

```bash
claude mcp add --transport http quartermaster https://qm.example.com/kits/mcp \
  --header "Authorization: Bearer $QUARTERMASTER_TOKEN"
```

With this header, Claude Code does not use the sign-in in the browser.
The shell puts the value of `QUARTERMASTER_TOKEN` into the configuration.
If the token changes, remove the server and add it again.

The *Connect* page also has hooks for Claude Code.
They remind the agent to call `resolve_kits` during long sessions.

## Claude chat

Claude in the browser, in the desktop app and on the phone uses a connector.
Claude connects from the cloud of Anthropic.
Thus the server must be reachable from the internet on port 443.

1. In Claude, open *Customize → Connectors*, choose *+ Add*, then *Add custom
   connector*.
   In a Team or Enterprise plan, an owner adds the connector first, under
   *Organization settings → Connectors*.
2. Enter the address of the MCP endpoint.
3. If your operator gave you a client id, enter it in the settings of the
   connector as your own OAuth client.
   Leave the secret empty.
4. Sign in.
5. Tell Claude what each chat is about.
   Add this text to your instructions in Claude (*Settings → Your Claude*, under
   *Instructions*):

   ```text
   When a Quartermaster connector is available, call its resolve_kits tool before you start a task. Describe the task, and pass as context one or two sentences on what this chat is about, who it is for and the field it belongs to. Judge the context from the chat, not from my job. Examples: "Planning meals and shopping for a private household." or "Building a Python web API for a small shop."
   ```

Quartermaster leaves out kits that do not fit the
[context](downstream-agent-guidance.md#the-context).
Without a context, a chat about dinner plans also gets the kits for coding.

For a Claude project with one topic, put a fixed context in the project
instructions instead:

```text
Context for Quartermaster: Planning meals and shopping for a private household.
```

## VS Code

1. Create the file `.vscode/mcp.json` in your project:

   ```json
   {
     "servers": {
       "quartermaster": {
         "type": "http",
         "url": "https://qm.example.com/kits/mcp"
       }
     }
   }
   ```

   If your identity provider needs a client id, add it:

   ```json
   {
     "servers": {
       "quartermaster": {
         "type": "http",
         "url": "https://qm.example.com/kits/mcp",
         "oauth": {
           "clientId": "<client-id>"
         }
       }
     }
   }
   ```

2. Start the server in VS Code.
   VS Code opens the browser to sign you in.

To use an [app token](#app-token) instead, let VS Code ask for it:

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "quartermaster-token",
      "description": "Quartermaster app token",
      "password": true
    }
  ],
  "servers": {
    "quartermaster": {
      "type": "http",
      "url": "https://qm.example.com/kits/mcp",
      "headers": {
        "Authorization": "Bearer ${input:quartermaster-token}"
      }
    }
  }
}
```

You can commit these files, because they contain no secret.

The Copilot harness of VS Code reads another file, `.mcp.json` in the root of
the project.
See the
[MCP configuration reference](https://code.visualstudio.com/docs/copilot/reference/mcp-configuration)
of VS Code for its format.

## opencode

Use an [app token](#app-token).
opencode loses the connection when a sign-in expires.
Add the server to `~/.config/opencode/opencode.json`:

```json
{
  "mcp": {
    "quartermaster": {
      "type": "remote",
      "url": "https://qm.example.com/kits/mcp",
      "headers": {
        "Authorization": "Bearer <app-token>"
      }
    }
  }
}
```

To keep the token out of the file, write `Bearer {env:QUARTERMASTER_TOKEN}`.
opencode then reads the environment variable.

To sign in through the browser instead:

1. Add the server with a client id:

   ```json
   {
     "mcp": {
       "quartermaster": {
         "type": "remote",
         "url": "https://qm.example.com/kits/mcp",
         "oauth": {
           "clientId": "<client-id>"
         }
       }
     }
   }
   ```

2. Sign in:

   ```bash
   opencode mcp auth quartermaster
   ```

The client must be a public client, without a secret.
It must allow the redirect address
`http://127.0.0.1:19876/mcp/oauth/callback`.

opencode 2 also has another format for this file.
See the [opencode documentation](https://opencode.ai/docs/mcp-servers/).

(copilot-coding-agent)=
## Copilot coding agent

This is the agent that works on GitHub itself.
GitHub also calls it Copilot cloud agent.
It cannot sign in to an MCP server, so it sends headers.

1. In the repository on GitHub, open *Settings → Copilot → MCP servers*.
2. Enter this configuration:

   ```json
   {
     "mcpServers": {
       "quartermaster": {
         "type": "http",
         "url": "https://qm.example.com/kits/mcp",
         "tools": ["resolve_kits", "get_kit"],
         "headers": {
           "X-Client-Id": "$COPILOT_MCP_CLIENT_ID",
           "X-Client-Secret": "$COPILOT_MCP_CLIENT_SECRET"
         }
       }
     }
   }
   ```

3. Create the secrets `COPILOT_MCP_CLIENT_ID` and `COPILOT_MCP_CLIENT_SECRET`
   for the agent.
   GitHub passes only names that start with `COPILOT_MCP_`.
   See [Configure MCP servers for your repository](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/configure-mcp-servers)
   for the place of the secrets.

Your operator gives you the client id and the secret.
The two headers work only if the operator set `QM_COPILOT_AUTH_ENABLED`.
The *Connect* page shows *Copilot* only in that case.

Without that setting, send an [app token](#app-token) instead.
Replace the two headers with this one:

```json
"Authorization": "Bearer $COPILOT_MCP_QUARTERMASTER_TOKEN"
```

The agent then acts as the owner of the token.

## Cursor

Add the server to `~/.cursor/mcp.json`, with an [app token](#app-token):

```json
{
  "mcpServers": {
    "quartermaster": {
      "url": "https://qm.example.com/kits/mcp",
      "headers": {
        "Authorization": "Bearer ${env:QUARTERMASTER_TOKEN}"
      }
    }
  }
}
```

Cursor reads the token from the environment variable `QUARTERMASTER_TOKEN`.
Set the variable before you start Cursor.

## Other agents

An agent needs an MCP client with the streamable HTTP transport.

1. Enter the address of the MCP endpoint.
2. If the agent cannot sign in by itself, send an [app token](#app-token) as a
   header:

   ```text
   Authorization: Bearer <app-token>
   ```

## Check the connection

Ask the agent to call `resolve_kits`.
Give it a short task, and say what the work is about.
If the agent shows a list of kits or says that no kit fits, the connection
works.

| Answer of the server | What to do |
| --- | --- |
| `Token has expired` | Sign in again, or get a new token. |
| `This app token is inactive: …` | Sign in to the web UI. |
| `Invalid token audience` | Ask your operator to check the client. |
| `Invalid token` | Check that you copied the whole token. |
| `Missing or malformed Authorization header` | Check the name and the form of the header. |

If the sign-in fails before you see one of these answers, ask your operator to
check the client id and the redirect address.

## Next steps

The agent calls `resolve_kits` for each task and loads the kits that match.
You do not have to add anything to your repositories.

- [How agents use Quartermaster in a repository](downstream-agent-guidance.md)
  tells you when a section in `AGENTS.md` helps.
- [See what Quartermaster did](diagnostics.md) tells you how to see which kits
  the agent got.
