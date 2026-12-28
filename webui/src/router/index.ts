import { createRouter, createWebHistory } from 'vue-router'

import { keepInvitation } from '@/composables/useInvitation'

// Without a session, the app shell shows the sign-in instead of these pages.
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
      path: '/spaces',
      name: 'spaces',
      component: () => import('@/views/SpacesView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/spaces/:slug',
      name: 'space',
      component: () => import('@/views/SpacesView.vue'),
      meta: requiresAuth,
    },
    {
      // Not below `/spaces`, where every name may be a space.
      path: '/admin/shared-runners',
      name: 'shared-runners',
      component: () => import('@/views/SpacesView.vue'),
      meta: requiresAuth,
    },
    {
      path: '/admin/unmanaged-spaces',
      name: 'unmanaged-spaces',
      component: () => import('@/views/SpacesView.vue'),
      meta: requiresAuth,
    },
    {
      // The link that managers send, with the token after `#`.
      path: '/invitation',
      name: 'invitation',
      component: () => import('@/views/InvitationView.vue'),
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
    { path: '/:unknown(.*)*', redirect: { name: 'kits' } },
  ],
})

// Takes the token out of the address, which the browser keeps in its history.
router.beforeEach((to) => {
  if (to.name !== 'invitation' || !to.hash) return
  keepInvitation(to.hash.slice(1))
  return { name: 'invitation', replace: true }
})

export default router
