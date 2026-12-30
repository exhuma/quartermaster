// The kits that spaces offer to each other. Agents never hear of them.

import { api } from '@/api'
import type { Offer } from '@/types/subscription'
import type { EntryRef } from './useKits'
import { useLoading } from './useLoading'

const { withLoading } = useLoading()

export const getOffers = () => withLoading(api.get<Offer[]>('/api/offers'))

/** Return the page to read an offered kit, before anybody subscribes. */
export function offerRoute({ name, space }: EntryRef) {
  return { name: 'offer', params: { space, name } }
}
