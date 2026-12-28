import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  api,
  ApiError,
  setAuthSuccessHandler,
  setUnauthorizedHandler,
  VENDOR_MEDIA_TYPE,
} from '@/api'

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': VENDOR_MEDIA_TYPE },
  })
}

let fetchMock: ReturnType<typeof vi.fn>

beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
  setUnauthorizedHandler(() => {})
  setAuthSuccessHandler(() => {})
})

afterEach(() => {
  vi.unstubAllGlobals()
})

/** The headers of the latest request. */
function sentHeaders(): Record<string, string> {
  return fetchMock.mock.lastCall![1].headers
}

describe('api client', () => {
  it('sends the vendor Accept type', async () => {
    fetchMock.mockResolvedValue(jsonResponse([]))
    await api.get('/api/kits')
    expect(sentHeaders().Accept).toBe(VENDOR_MEDIA_TYPE)
  })

  it('sends the CSRF header with changes only', async () => {
    fetchMock.mockImplementation(async () => jsonResponse({}))
    await api.get('/api/kits')
    expect(sentHeaders()['X-CSRF-Protection']).toBeUndefined()
    for (const change of [api.post, api.put, api.delete]) {
      await change('/api/kits')
      expect(sentHeaders()['X-CSRF-Protection']).toBe('1')
    }
  })

  it('sets the vendor Content-Type only when a body is sent', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ ok: true }))
    await api.post('/api/kits', { a: 1 })
    const init = fetchMock.mock.calls[0][1] as RequestInit
    const headers = init.headers as Record<string, string>
    expect(headers['Content-Type']).toBe(VENDOR_MEDIA_TYPE)
    expect(init.body).toBe(JSON.stringify({ a: 1 }))
  })

  it.each([{ detail: 'nope' }, { code: 'refused', message: 'nope' }])(
    'throws ApiError with the status and the text of %j',
    async (body) => {
      fetchMock.mockResolvedValue(jsonResponse(body, 422))
      await expect(api.post('/api/kits', {})).rejects.toMatchObject({
        status: 422,
        message: 'nope',
      })
    }
  )

  it('invokes the unauthorized handler on 401', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    fetchMock.mockResolvedValue(jsonResponse({ detail: 'x' }, 401))
    await expect(api.get('/api/kits')).rejects.toBeInstanceOf(ApiError)
    expect(handler).toHaveBeenCalledOnce()
  })

  it('invokes the auth-success handler on a 2xx response', async () => {
    const onSuccess = vi.fn()
    setAuthSuccessHandler(onSuccess)
    fetchMock.mockResolvedValue(jsonResponse([]))
    await api.get('/api/kits')
    expect(onSuccess).toHaveBeenCalledOnce()
  })

  it('returns null for a 204 response', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }))
    expect(await api.delete('/api/kits/x')).toBeNull()
  })
})
