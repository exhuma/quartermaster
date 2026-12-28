import { describe, expect, it } from 'vitest'

import { agentGuides, MCP_SERVER_NAME } from '@/docs/agentGuides'
import claudeSettings from '@/docs/claude-code/settings.json?raw'

const url = 'https://qm.example.test/mcp'
const block = '## Quartermaster\n\nContext: <what this project does>\n'

/** Return everything the guide of one agent offers to copy. */
function snippets(id: string, clientId: string | null = null): string {
  const guides = agentGuides({
    mcp_url: url,
    mcp_client_id: clientId,
    agents_md_block: block,
  })
  const steps = guides.find((guide) => guide.id === id)?.steps ?? []
  return steps.flatMap((s) => s.snippets.map((x) => x.code)).join('\n')
}

describe('agentGuides', () => {
  it('registers the server under the name the hooks wait for', () => {
    const matchers = JSON.parse(claudeSettings).hooks.PostToolUse.map(
      (entry: { matcher: string }) => entry.matcher
    )
    expect(matchers).toContain(`mcp__${MCP_SERVER_NAME}__resolve_kits`)
    expect(snippets('claude-code')).toContain(`http ${MCP_SERVER_NAME} ${url}`)
  })

  it('shows the AGENTS.md block the server sends', () => {
    expect(snippets('claude-code')).toContain(block.trimEnd())
  })

  it('guides Claude chat to a context for every chat', () => {
    const ids = agentGuides({
      mcp_url: url,
      mcp_client_id: null,
      agents_md_block: block,
    }).map((guide) => guide.id)
    expect(ids.indexOf('claude-chat')).toBe(ids.indexOf('claude-code') + 1)
    expect(snippets('claude-chat')).toContain(url)
    expect(snippets('claude-chat')).toContain('call its resolve_kits tool')
    expect(snippets('claude-chat')).toContain(
      'Context for Quartermaster: Planning meals'
    )
    expect(snippets('claude-chat', 'qm-cli')).toContain('qm-cli')
  })

  it('gives VS Code the portable file with the client id', () => {
    const [file, block] = snippets('vs-code', 'qm-cli').split('\n##')
    expect(block).toBeDefined()
    expect(JSON.parse(file)).toEqual({
      mcpServers: {
        [MCP_SERVER_NAME]: { type: 'http', url, oauthClientId: 'qm-cli' },
      },
    })
  })

  it('gives Copilot on GitHub an app token from a secret it can read', () => {
    const { mcpServers } = JSON.parse(snippets('copilot').split('\n##')[0])
    expect(mcpServers[MCP_SERVER_NAME]).toMatchObject({
      url,
      headers: { Authorization: 'Bearer $COPILOT_MCP_QUARTERMASTER_TOKEN' },
    })
  })

  it.each(['claude-code', 'vs-code', 'opencode'])(
    'gives %s the client id when there is one',
    (id) => {
      expect(snippets(id, 'qm-cli')).toContain('qm-cli')
      expect(snippets(id)).not.toMatch(/undefined|null/)
    }
  )
})
