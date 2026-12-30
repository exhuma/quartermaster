// Reading and changing one space. Errors are thrown to the caller.

import { api } from '@/api'
import type {
  Invitation,
  LinkedRole,
  Member,
  NewInvitation,
  Permission,
  Space,
  SpaceChange,
} from '@/types/space'
import type { Subscription, SubscriptionChange } from '@/types/subscription'
import { useLoading } from './useLoading'

const { withLoading } = useLoading()
const enc = encodeURIComponent

export function useSpace(slug: string) {
  const space = `/api/spaces/${enc(slug)}`
  const member = (id: string) => `${space}/members/${enc(id)}`
  // In the query, because the name of a role can contain slashes.
  const linked = (role: string) => `${space}/roles?role=${enc(role)}`

  const subscription = (provider: string) =>
    `${space}/subscriptions/${enc(provider)}`

  return {
    getSpace: () => withLoading(api.get<Space>(space)),
    changeSpace: (change: SpaceChange) =>
      withLoading(api.put<Space>(space, change)),
    deleteSpace: () => withLoading(api.delete(space)),

    getMembers: () => withLoading(api.get<Member[]>(`${space}/members`)),
    changeMember: (id: string, permissions: Permission[]) =>
      withLoading(api.put<Member>(member(id), { permissions })),
    removeMember: (id: string) => withLoading(api.delete(member(id))),

    getInvitations: () =>
      withLoading(api.get<Invitation[]>(`${space}/invitations`)),
    invite: (permissions: Permission[], note: string) =>
      withLoading(
        api.post<NewInvitation>(`${space}/invitations`, { permissions, note })
      ),
    withdraw: (id: string) =>
      withLoading(api.delete(`${space}/invitations/${enc(id)}`)),

    getRoles: () => withLoading(api.get<LinkedRole[]>(`${space}/roles`)),
    linkRole: (role: string, permissions: Permission[]) =>
      withLoading(api.put<LinkedRole>(linked(role), { permissions })),
    unlinkRole: (role: string) => withLoading(api.delete(linked(role))),

    getSubscriptions: () =>
      withLoading(api.get<Subscription[]>(`${space}/subscriptions`)),
    subscribe: (provider: string, change: SubscriptionChange) =>
      withLoading(api.put<Subscription>(subscription(provider), change)),
    unsubscribe: (provider: string) =>
      withLoading(api.delete(subscription(provider))),
    getSubscribers: () =>
      withLoading(api.get<{ name: string }[]>(`${space}/subscribers`)),
  }
}
