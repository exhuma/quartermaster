import { describe, expect, it } from 'vitest'

import { useInvitation } from '@/composables/useInvitation'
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

  it('takes the token of an invitation out of the address and keeps it', async () => {
    await router.push('/invitation#inv_secret')
    expect(router.currentRoute.value.fullPath).toBe('/invitation')
    expect(window.location.href).not.toContain('inv_secret')
    expect(useInvitation().token.value).toBe('inv_secret')
    // The sign-in leaves the page and comes back.
    expect(sessionStorage.getItem('qm.invitation')).toBe('inv_secret')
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
