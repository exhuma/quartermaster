// Where the kits and prompts of a space come from, and what reads them.

export type Adapter = 'git' | 'gitlab' | 'folder'

/** The settings of a source; which ones there are depends on its adapter. */
export interface SourceSettings {
  url?: string
  ref?: string | null
  path?: string
  groups?: string[]
  projects?: string[]
  folder?: string
}

export interface SourceProblem {
  code: string
  /** What it is about, such as a file; may be empty. */
  subject: string
  message: string
}

export interface Source {
  id: string
  name: string
  adapter: Adapter
  settings: SourceSettings
  /** How it is read. The server never sends a token. */
  credential: { kind: 'none' | 'runner' | 'stored'; name: string | null }
  /** Null: any runner that can read it. */
  runner_id: string | null
  interval_seconds: number
  activity: 'idle' | 'queued' | 'running'
  /** It has waited so long that probably no runner can read it. */
  waiting_for_runner: boolean
  last_sync_at: string | null
  last_success_at: string | null
  /** `partial`: it was read, but something in it is wrong. */
  last_status: 'never' | 'succeeded' | 'partial' | 'failed'
  problems: SourceProblem[]
  files: number
}

export interface SourceChange {
  name: string
  settings: SourceSettings
  /** Null keeps the present one. */
  credential:
    | { kind: 'none' }
    | { kind: 'runner'; name: string }
    | { kind: 'stored'; token: string }
    | null
  runner_id: string | null
  interval_seconds: number
}

export interface Runner {
  id: string
  name: string
  /** Works for every space that accepts shared runners. */
  shared: boolean
  /** Started by the server itself. */
  built_in: boolean
  online: boolean
  created_at: string
  last_seen_at: string | null
  /** Empty until it has connected once. */
  adapters: Adapter[]
  /** Null: it reads from any server. */
  hosts: string[] | null
  folders: string[]
  /** Names of access tokens. */
  credentials: string[]
}

export interface NewRunner extends Runner {
  /** The server shows it only once. */
  token: string
}
