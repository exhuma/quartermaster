// How to connect each coding agent, as shown on the Connect page. Every guide
// registers the MCP server under MCP_SERVER_NAME: the shipped Claude Code hooks
// match `mcp__<name>__resolve_kits` and stay silent for any other name.

import type { IntegrationInfo } from '@/types/kit'
import editReminder from './claude-code/qm-edit-reminder.sh?raw'
import promptReminder from './claude-code/qm-prompt-reminder.sh?raw'
import recordResolve from './claude-code/qm-record-resolve.sh?raw'
import claudeSettings from './claude-code/settings.json?raw'

export const MCP_SERVER_NAME = 'quartermaster'

export interface GuideStep {
  /** The heading; a step without one continues the step before. */
  title?: string
  text?: string
  /** Copyable snippets, each with the file it belongs to, if any. */
  snippets: { code: string; file?: string }[]
}

export interface AgentGuide {
  id: string
  title: string
  steps: GuideStep[]
}

// The block comes from the server (the canonical asset, also embedded in the
// integrate_project prompt and docs/user/downstream-agent-guidance.md).
function agentsMdStep(block: string): GuideStep {
  return {
    title: 'Fix the context of a repository (optional)',
    text:
      'The server tells the agent what to do, and the agent works out what ' +
      'your project is about. If it gets that wrong, or never calls ' +
      'resolve_kits, add this to your AGENTS.md or CLAUDE.md and fill in the ' +
      'Context line. The integrate_project prompt does it for you.',
    snippets: [{ code: block.trimEnd() }],
  }
}

const HOOKS_STEP: GuideStep = {
  title: 'Remind it during long sessions (optional)',
  text:
    'Agents forget instructions over time. These hooks repeat the reminder. ' +
    'Make the scripts executable.',
  snippets: [
    { file: '.claude/settings.json', code: claudeSettings },
    { file: '.claude/hooks/qm-prompt-reminder.sh', code: promptReminder },
    { file: '.claude/hooks/qm-edit-reminder.sh', code: editReminder },
    { file: '.claude/hooks/qm-record-resolve.sh', code: recordResolve },
  ],
}

function json(value: unknown): string {
  return JSON.stringify(value, null, 2)
}

function claudeCode(url: string, clientId: string | null): GuideStep {
  const login = clientId
    ? ` \\\n  --client-id ${clientId} --callback-port 8080`
    : ''
  return {
    title: 'Add the server',
    text: 'Then run /mcp in Claude Code to sign in.',
    snippets: [
      {
        code: `claude mcp add --transport http ${MCP_SERVER_NAME} ${url}${login}`,
      },
    ],
  }
}

const CLAUDE_CHAT_INSTRUCTIONS =
  'When a Quartermaster connector is available, call its resolve_kits tool ' +
  'before you start a task. Describe the task, and pass as context one or ' +
  'two sentences on what this chat is about, who it is for and the field it ' +
  'belongs to. Judge the context from the chat, not from my job. Examples: ' +
  '"Planning meals and shopping for a private household." or "Building a ' +
  'Python web API for a small shop."'

function claudeChat(url: string, clientId: string | null): GuideStep[] {
  const login = clientId
    ? ' If your identity provider needs a fixed client id, open the advanced ' +
      'settings of the connector and enter the one below. The client must ' +
      'allow the redirect address Claude uses for connectors.'
    : ''
  return [
    {
      title: 'Add the server',
      text:
        'In Claude, open Customize > Connectors, choose “+ Add”, then “Add ' +
        'custom connector”. Enter this address and sign in. In a Team or ' +
        'Enterprise plan, an owner adds it first under Organization ' +
        'settings > Connectors. Claude connects from Anthropic’s cloud, so ' +
        'this server must be reachable from the internet on port 443.' +
        login,
      snippets: [
        { code: url },
        ...(clientId ? [{ file: 'Client id', code: clientId }] : []),
      ],
    },
    {
      title: 'Tell Claude what each chat is about',
      text:
        'Quartermaster leaves out kits that do not fit the context. Without ' +
        'one, a chat about dinner plans also gets the kits for coding. Add ' +
        'this to your instructions in Claude (Settings > Your Claude, under ' +
        'Instructions):',
      snippets: [{ code: CLAUDE_CHAT_INSTRUCTIONS }],
    },
    {
      text:
        'For a Claude project with one topic, put a fixed context in the ' +
        'project instructions instead.',
      snippets: [
        {
          code:
            'Context for Quartermaster: Planning meals and shopping for a ' +
            'private household.',
        },
      ],
    },
  ]
}

// `.mcp.json` in the root of the project, which other agents read as well.
function vsCode(url: string, clientId: string | null): GuideStep {
  const server = {
    type: 'http',
    url,
    ...(clientId ? { oauthClientId: clientId } : {}),
  }
  return {
    title: 'Add the server',
    text:
      'Create this file in the root of your project. VS Code opens the ' +
      'browser to sign you in. The file has no secrets, so you can commit it.',
    snippets: [
      {
        file: '.mcp.json',
        code: json({ mcpServers: { [MCP_SERVER_NAME]: server } }),
      },
    ],
  }
}

function opencode(url: string, clientId: string | null): GuideStep[] {
  const file = '~/.config/opencode/opencode.json'
  const config = (extra: object) =>
    json({ mcp: { [MCP_SERVER_NAME]: { type: 'remote', url, ...extra } } })
  return [
    {
      title: 'Add the server with an app token',
      text:
        'Recommended, because opencode loses the connection when a sign-in ' +
        'expires. Create the token under “App tokens”.',
      snippets: [
        {
          file,
          code: config({ headers: { Authorization: 'Bearer <app-token>' } }),
        },
      ],
    },
    {
      title: 'Or sign in through the browser',
      text:
        'Needs a public client (no secret) that allows the redirect address ' +
        'http://127.0.0.1:19876/mcp/oauth/callback.',
      snippets: [
        {
          file,
          code: config({ oauth: { clientId: clientId ?? '<client-id>' } }),
        },
        { code: `opencode mcp auth ${MCP_SERVER_NAME}` },
      ],
    },
  ]
}

// The agent that works on GitHub itself. It cannot open a browser, and GitHub
// passes it only the secrets whose names start with COPILOT_MCP_.
function copilot(url: string): GuideStep {
  const secret = 'COPILOT_MCP_QUARTERMASTER_TOKEN'
  const server = {
    type: 'http',
    url,
    tools: ['resolve_kits', 'get_kit'],
    headers: { Authorization: `Bearer $${secret}` },
  }
  return {
    title: 'Add the server with an app token',
    text:
      'Create the token under “App tokens”. In the repository on GitHub, open ' +
      'Settings > Copilot > MCP servers and enter this configuration. Then ' +
      `create the secret ${secret} for the agent, with the token as its value.`,
    snippets: [{ code: json({ mcpServers: { [MCP_SERVER_NAME]: server } }) }],
  }
}

/** Return the setup guides for this server, the most used agents first. */
export function agentGuides(
  info: Pick<IntegrationInfo, 'mcp_url' | 'mcp_client_id' | 'agents_md_block'>
): AgentGuide[] {
  const { mcp_url: url, mcp_client_id: clientId } = info
  const AGENTS_MD_STEP = agentsMdStep(info.agents_md_block)
  return [
    {
      id: 'claude-code',
      title: 'Claude Code',
      steps: [claudeCode(url, clientId), AGENTS_MD_STEP, HOOKS_STEP],
    },
    {
      id: 'claude-chat',
      title: 'Claude chat',
      steps: claudeChat(url, clientId),
    },
    {
      id: 'vs-code',
      title: 'VS Code',
      steps: [vsCode(url, clientId), AGENTS_MD_STEP],
    },
    {
      id: 'opencode',
      title: 'opencode',
      steps: [...opencode(url, clientId), AGENTS_MD_STEP],
    },
    {
      id: 'copilot',
      title: 'Copilot on GitHub',
      steps: [copilot(url), AGENTS_MD_STEP],
    },
    {
      id: 'other',
      title: 'Other agents',
      steps: [
        {
          title: 'Add the server',
          text:
            'Use the streamable HTTP transport. If the agent cannot sign in by ' +
            'itself, create an app token and send it as a header.',
          snippets: [
            { code: url },
            { code: 'Authorization: Bearer <app-token>' },
          ],
        },
        AGENTS_MD_STEP,
      ],
    },
  ]
}
