import { describe, expect, it } from 'vitest'

import { isIncomplete, sourceChange, sourceForm } from '@/sourceForm'
import type { Source } from '@/types/source'

const gitlab = {
  name: 'Team kits',
  adapter: 'gitlab',
  settings: {
    url: 'https://gitlab.example.com',
    groups: ['team/kits', 'team/more'],
    projects: [],
    ref: null,
    path: '',
  },
  credential: { kind: 'stored', name: null },
  runner_id: 'r1',
  interval_seconds: 600,
} as unknown as Source

describe('sourceForm', () => {
  it('sends a source back as it was, and keeps its stored token', () => {
    expect(sourceChange(sourceForm(gitlab))).toEqual({
      name: gitlab.name,
      settings: gitlab.settings,
      credential: null,
      runner_id: 'r1',
      interval_seconds: 600,
    })
  })

  it('sends only what the chosen kind of source has', () => {
    const form = {
      ...sourceForm(gitlab),
      adapter: 'folder' as const,
      folder: ' kits ',
    }
    expect(sourceChange(form)).toMatchObject({
      settings: { folder: 'kits', path: '' },
      credential: { kind: 'none' },
    })
    expect(sourceChange(form).settings).not.toHaveProperty('url')
  })

  it.each([
    { name: ' ' },
    { url: '' },
    { groups: ' \n', projects: '' },
    { credential: 'stored' as const, token: '' },
    { credential: 'runner' as const, tokenName: '' },
    { minutes: 0 },
  ])('is incomplete with %o', (missing) => {
    const form = sourceForm(gitlab)
    expect(isIncomplete(form)).toBe(false)
    expect(isIncomplete({ ...form, ...missing })).toBe(true)
  })
})
