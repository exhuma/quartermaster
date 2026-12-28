import { describe, expect, it } from 'vitest'

import router from '@/router'

describe('router table', () => {
  it('opens on the kits', () => {
    const start = router.getRoutes().find((route) => route.path === '/')
    expect(start?.redirect).toEqual({ name: 'kits' })
  })

  it('serves the kit list at /catalog, still named "kits"', () => {
    const resolved = router.resolve('/catalog')
    expect(resolved.name).toBe('kits')
    expect(resolved.meta.requiresAuth).toBe(true)
  })

  it('serves a public changelog at /changelog', () => {
    const resolved = router.resolve('/changelog')
    expect(resolved.name).toBe('changelog')
    expect(resolved.meta.requiresAuth).toBeFalsy()
  })

  it('does not expose the kit list at /kits (reserved by the MCP mount)', () => {
    // /kits* is the backend MCP mount and 404s in the SPA fallback, so the
    // catalog must never live there.
    expect(router.resolve('/catalog').path).not.toBe('/kits')
    expect(router.resolve('/kits').name).not.toBe('kits')
  })
})
