import { createRouter, createWebHistory } from 'vue-router'
import type { RouteLocationNormalized } from 'vue-router'

import { userManager } from '@/auth/oidc'
import { authDisabled, devAuth } from '@/config'

// Protected routes require a live OIDC session. Store the target path as
// `state` so the callback can return the user there after login. Exported
// so it can be unit-tested without driving a full navigation.
export async function authGuard(to: RouteLocationNormalized): Promise<boolean> {
  if (to.meta.requiresAuth) {
    // Auth-less mode: no OIDC session exists and none is needed, so every
    // protected route is freely navigable (the backend enforces nothing).
    if (authDisabled) {
      return true
    }
    // Dev-only bypass: `devAuth` folds to literal `false` in production, so
    // this short-circuit is removed from the production build entirely.
    if (devAuth) {
      return true
    }
    const user = await userManager.getUser()
    if (!user || user.expired) {
      await userManager.signinRedirect({ state: to.fullPath })
      return false
    }
  }
  return true
}

const requiresAuth = { requiresAuth: true }

const router = createRouter({
  history: createWebHistory(),
  routes: [
    // There is no start page: the kits are it (signing in first if needed).
    { path: '/', redirect: { name: 'kits' } },
    {
      // Not `/kits`: the backend's MCP mount owns that prefix.
      path: '/catalog',
      name: 'kits',
      component: () => import('@/views/KitsView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/kit/:name/:version?',
      name: 'kit',
      component: () => import('@/views/KitsView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/private-kit/:name/:version?',
      name: 'private-kit',
      component: () => import('@/views/KitsView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/teams',
      name: 'teams',
      component: () => import('@/views/TeamsView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/teams/:id',
      name: 'team',
      component: () => import('@/views/TeamsView.vue'),
      meta: requiresAuth,
    },
    {
      // Not below `/teams`, where every name may be a team.
      path: '/company-catalog',
      name: 'company-catalog',
      component: () => import('@/views/TeamsView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/offers',
      name: 'offers',
      component: () => import('@/views/OffersView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/prompts',
      name: 'prompts',
      component: () => import('@/views/PromptsView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/prompt/:name',
      name: 'prompt',
      component: () => import('@/views/PromptsView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/private-prompt/:name',
      name: 'private-prompt',
      component: () => import('@/views/PromptsView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/metrics',
      name: 'metrics',
      component: () => import('@/views/MetricsView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/connect/:topic?',
      name: 'connect',
      component: () => import('@/views/ConnectView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/admin/app-tokens',
      name: 'admin-app-tokens',
      component: () => import('@/views/AdminAppTokensView.vue'),
      meta: requiresAuth,
    },
    {
      // Public, like the data it shows.
      path: '/changelog',
      name: 'changelog',
      component: () => import('@/views/ChangelogView.vue'),
    },
    {
      path: '/auth/callback',
      name: 'auth-callback',
      component: () => import('@/views/AuthCallbackView.vue'),
    },
    { path: '/:unknown(.*)*', redirect: { name: 'kits' } },
  ],
})

router.beforeEach(authGuard)

export default router
