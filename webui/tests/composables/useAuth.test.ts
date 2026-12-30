import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const me = { sub: 'u1', label: 'Alice', admin: false, editor: false }

const assign = vi.fn()
let answers: Record<string, () => Response>

function json(data: unknown, status = 200): () => Response {
  return () => new Response(JSON.stringify(data), { status })
}

/** Load the page: a new copy of every module, as the browser does it. */
async function loadPage() {
  vi.resetModules()
  const { api } = await import('@/api')
  const { initAuth, useAuth } = await import('@/composables/useAuth')
  const auth = useAuth()
  await initAuth()
  return { api, auth }
}

beforeEach(() => {
  assign.mockReset()
  sessionStorage.clear()
  answers = {
    '/auth/session': json({ signed_in: true, fixed_user: false }),
    '/api/me': json(me),
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (path: string) => answers[path]())
  )
  vi.stubGlobal('location', {
    pathname: '/kit/module-x',
    search: '?tab=a&b=c',
    assign,
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('useAuth', () => {
  it('restores the session on a page load', async () => {
    const { auth } = await loadPage()
    expect(auth.checked.value).toBe(true)
    expect(auth.isAuthenticated.value).toBe(true)
    expect(auth.displayName.value).toBe('Alice')
  })

  it('leaves a signed-out visitor where they are', async () => {
    answers['/auth/session'] = json({ signed_in: false, fixed_user: false })
    answers['/api/kits'] = json({ detail: 'sign in first' }, 401)
    const { api, auth } = await loadPage()
    await expect(api.get('/api/kits')).rejects.toThrow('sign in first')
    expect(auth.checked.value).toBe(true)
    expect(auth.isAuthenticated.value).toBe(false)
    expect(auth.error.value).toBeNull()
    expect(assign).not.toHaveBeenCalled()
  })

  it.each(['/auth/session', '/api/me'])(
    'tells an outage from being signed out when %s fails',
    async (path) => {
      answers[path] = json({ detail: 'try again later' }, 503)
      const { auth } = await loadPage()
      expect(auth.error.value?.kind).toBe('unavailable')
      expect(auth.isAuthenticated.value).toBe(false)

      answers[path] = json({ ...me, signed_in: true, fixed_user: false })
      await auth.restoreSession()
      expect(auth.error.value).toBeNull()
      expect(auth.isAuthenticated.value).toBe(true)
    }
  )

  it('returns to the current page after the sign-in', async () => {
    const { auth } = await loadPage()
    auth.signIn()
    expect(assign).toHaveBeenCalledWith(
      '/auth/login?return_to=%2Fkit%2Fmodule-x%3Ftab%3Da%26b%3Dc'
    )
  })

  it('signs in again once when the session ends, then shows an error', async () => {
    const expired = json({ detail: 'sign in first' }, 401)
    const first = await loadPage()
    answers['/api/kits'] = expired
    await Promise.allSettled([
      first.api.get('/api/kits'),
      first.api.get('/api/kits'),
    ])
    expect(assign).toHaveBeenCalledOnce()
    expect(first.auth.authError.value).toBeNull()

    // Back from the provider, and the server still refuses the session.
    answers['/api/me'] = expired
    const second = await loadPage()
    expect(assign).toHaveBeenCalledOnce()
    expect(second.auth.authError.value).not.toBeNull()
  })

  it('signs in again for a later end of a session', async () => {
    answers['/api/kits'] = json({ detail: 'sign in first' }, 401)
    for (let visit = 0; visit < 2; visit++) {
      // The successful /api/me of the page load ends the episode.
      const { api } = await loadPage()
      await expect(api.get('/api/kits')).rejects.toThrow()
    }
    expect(assign).toHaveBeenCalledTimes(2)
  })

  it.each([['https://idp.example.test/logout'], [null]])(
    'signs out and goes on to %s',
    async (url) => {
      const { auth } = await loadPage()
      answers['/auth/logout'] = json({ sign_out_url: url })
      await auth.signOut()
      expect(auth.isAuthenticated.value).toBe(false)
      expect(assign.mock.calls).toEqual(url ? [[url]] : [])
    }
  )

  it('does not claim to be signed out when the sign-out fails', async () => {
    const { auth } = await loadPage()
    answers['/auth/logout'] = json({ message: 'broken' }, 500)
    await auth.signOut()
    expect(auth.error.value?.text).toBe('broken')
    // Only then does the app shell show the error, and not the page.
    expect(auth.isAuthenticated.value).toBe(false)
    await auth.restoreSession()
    expect(auth.isAuthenticated.value).toBe(true)
  })
})
