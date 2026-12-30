// What the form of a source holds, and how it becomes a request.
//
// The form keeps the fields of every kind of source, so that switching the
// kind loses nothing. Only those of the chosen kind are sent.

import type { Adapter, Source, SourceChange } from '@/types/source'

export interface SourceForm {
  adapter: Adapter
  name: string
  url: string
  ref: string
  path: string
  /** One per line. */
  groups: string
  projects: string
  folder: string
  /** `keep`: the stored token stays. */
  credential: 'none' | 'keep' | 'stored' | 'runner'
  token: string
  tokenName: string
  runnerId: string | null
  minutes: number
}

/** Fill the form with a source, or with the defaults of a new one. */
export function sourceForm(source?: Source): SourceForm {
  const { settings = {}, credential } = source ?? {}
  return {
    adapter: source?.adapter ?? 'git',
    name: source?.name ?? '',
    url: settings.url ?? '',
    ref: settings.ref ?? '',
    path: settings.path ?? '',
    groups: (settings.groups ?? []).join('\n'),
    projects: (settings.projects ?? []).join('\n'),
    folder: settings.folder ?? '',
    credential:
      credential?.kind === 'stored' ? 'keep' : (credential?.kind ?? 'none'),
    token: '',
    tokenName: credential?.name ?? '',
    runnerId: source?.runner_id ?? null,
    minutes: (source?.interval_seconds ?? 300) / 60,
  }
}

function lines(text: string): string[] {
  return text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
}

function settingsOf(form: SourceForm): SourceChange['settings'] {
  const path = form.path.trim()
  if (form.adapter === 'folder') return { folder: form.folder.trim(), path }
  const place = { url: form.url.trim(), ref: form.ref.trim() || null, path }
  if (form.adapter === 'git') return place
  return {
    ...place,
    groups: lines(form.groups),
    projects: lines(form.projects),
  }
}

function credentialOf(form: SourceForm): SourceChange['credential'] {
  if (form.adapter === 'folder') return { kind: 'none' }
  return {
    none: { kind: 'none' } as const,
    keep: null,
    stored: { kind: 'stored', token: form.token.trim() } as const,
    runner: { kind: 'runner', name: form.tokenName.trim() } as const,
  }[form.credential]
}

/** Build the request that saves the form. */
export function sourceChange(form: SourceForm): SourceChange {
  return {
    name: form.name.trim(),
    settings: settingsOf(form),
    credential: credentialOf(form),
    runner_id: form.runnerId,
    interval_seconds: Math.round(form.minutes * 60),
  }
}

/** Whether the form lacks something that the server would refuse. */
export function isIncomplete(form: SourceForm): boolean {
  const { settings, credential, name } = sourceChange(form)
  const place =
    form.adapter === 'folder'
      ? settings.folder
      : settings.url &&
        (form.adapter === 'git' ||
          settings.groups?.length ||
          settings.projects?.length)
  const secret =
    !credential ||
    (credential.kind === 'stored'
      ? credential.token
      : credential.kind === 'none' || credential.name)
  return !name || !place || !secret || !(form.minutes >= 1)
}
