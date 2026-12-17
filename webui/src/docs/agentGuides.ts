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
  title: string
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
    title: 'Tell the agent to use it',
    text:
      'Add this to the AGENTS.md or CLAUDE.md of your repository and fill in ' +
      'the Context line. Or ask the agent to run the integrate_project prompt.',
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

function vsCode(url: string, clientId: string | null): GuideStep {
  const server = {
    type: 'http',
    url,
    ...(clientId ? { oauth: { clientId } } : {}),
  }
  return {
    title: 'Add the server',
    text: 'VS Code opens the browser to sign you in.',
    snippets: [
      {
        file: '.vscode/mcp.json',
        code: json({ servers: { [MCP_SERVER_NAME]: server } }),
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

/** Return the setup guides for this server, the most used agents first. */
export function agentGuides(
  info: Pick<
    IntegrationInfo,
    'mcp_url' | 'mcp_client_id' | 'copilot_auth_enabled' | 'agents_md_block'
  >
): AgentGuide[] {
  const { mcp_url: url, mcp_client_id: clientId } = info
  const AGENTS_MD_STEP = agentsMdStep(info.agents_md_block)
  const guides: AgentGuide[] = [
    {
      id: 'claude-code',
      title: 'Claude Code',
      steps: [claudeCode(url, clientId), AGENTS_MD_STEP, HOOKS_STEP],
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
  ]
  if (info.copilot_auth_enabled) {
    guides.push({
      id: 'copilot',
      title: 'Copilot',
      steps: [
        {
          title: 'Add the server',
          text: 'Copilot sends these headers instead of signing in.',
          snippets: [
            { code: url },
            {
              code:
                'X-Client-Id: <your-client-id>\n' +
                'X-Client-Secret: <your-client-secret>',
            },
          ],
        },
      ],
    })
  }
  guides.push({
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
  })
  return guides
}
