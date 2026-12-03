// Client snippets of the Integrate page. Every snippet registers the MCP
// server under MCP_SERVER_NAME: the shipped Claude Code hooks match
// `mcp__<name>__resolve_kits`, so any other name leaves them silent
// (tests/docs/integrationSnippets.test.ts ties the two together).
export const MCP_SERVER_NAME = 'quartermaster'

// Public client id for providers where clients cannot register themselves.
type ClientId = string | null | undefined

export const vscodeSnippet = (url: string, clientId?: ClientId): string =>
  `// .vscode/mcp.json
{
  "servers": {
    "${MCP_SERVER_NAME}": {
      "type": "http",
      "url": "${url}"${clientId ? `,\n      "oauth": { "clientId": "${clientId}" }` : ''}
    }
  }
}
// VS Code discovers the identity provider via the server's OAuth well-known docs
// and runs a browser PKCE sign-in automatically.`

export const claudeSnippet = (url: string, clientId?: ClientId): string =>
  `claude mcp add --transport http ${MCP_SERVER_NAME} ${url}${
    clientId ? ` \\\n  --client-id ${clientId} --callback-port 8080` : ''
  }
# Authenticate via the browser OAuth flow when prompted.`

export const opencodeSnippet = (url: string, clientId?: ClientId): string =>
  `// ~/.config/opencode/opencode.jsonc
//
// RECOMMENDED for opencode: a long-lived token. opencode's OAuth refresh is
// unreliable, so the OIDC flow below drops the connection once the access
// token expires. Mint a token in "App tokens" below and send it as a static
// Authorization header — it never needs refreshing:
{
  "mcp": {
    "${MCP_SERVER_NAME}": {
      "type": "remote",
      "url": "${url}",
      "headers": { "Authorization": "Bearer <your-app-token>" }
    }
  }
}
//
// --- OR, the OAuth flow (may need periodic re-auth) ---
// {
//   "mcp": {
//     "${MCP_SERVER_NAME}": {
//       "type": "remote",
//       "url": "${url}",
//       "oauth": { "clientId": "${clientId ?? '<public-client-id>'}" }
//     }
//   }
// }
// Use a PUBLIC client (no secret) with the authorization code flow and PKCE.
// A confidential client fails the token exchange with invalid_client.
// opencode's callback must be registered as a redirect URI of that client:
//   http://127.0.0.1:19876/mcp/oauth/callback
// Then authenticate:  opencode mcp auth ${MCP_SERVER_NAME}`
