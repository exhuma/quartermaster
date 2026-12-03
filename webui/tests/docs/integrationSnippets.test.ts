import { describe, expect, it } from 'vitest'

import claudeSettings from '@/docs/claude-code/settings.json?raw'
import {
  MCP_SERVER_NAME,
  claudeSnippet,
  opencodeSnippet,
  vscodeSnippet,
} from '@/docs/integrationSnippets'

const url = 'https://qm.example.test/mcp'

describe('Integrate page snippets and the shipped hooks', () => {
  it('registers the server under the name the hook matcher expects', () => {
    const matchers = JSON.parse(claudeSettings).hooks.PostToolUse.map(
      (entry: { matcher: string }) => entry.matcher
    )
    expect(matchers).toContain(`mcp__${MCP_SERVER_NAME}__resolve_kits`)
  })

  it.each([
    ['vscode', vscodeSnippet(url), `"${MCP_SERVER_NAME}": {`],
    ['claude', claudeSnippet(url), `http ${MCP_SERVER_NAME} ${url}`],
    ['opencode', opencodeSnippet(url), `"${MCP_SERVER_NAME}": {`],
  ])(
    'the %s snippet uses the server name and no other',
    (_n, snippet, entry) => {
      expect(snippet).toContain(entry)
      expect(snippet).not.toContain('instructions')
    }
  )

  it.each([
    ['vscode', vscodeSnippet],
    ['claude', claudeSnippet],
    ['opencode', opencodeSnippet],
  ])('the %s snippet carries a preconfigured client id', (_n, build) => {
    expect(build(url, 'qm-cli')).toContain('qm-cli')
    expect(build(url)).not.toContain('undefined')
  })
})
