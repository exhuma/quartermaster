// The runners that may work for a space, or for null the shared ones.

import { api } from '@/api'
import type { NewRunner, Runner } from '@/types/source'
import { useLoading } from './useLoading'

const { withLoading } = useLoading()

export function useRunners(slug: string | null) {
  const runners =
    slug === null
      ? '/api/shared-runners'
      : `/api/spaces/${encodeURIComponent(slug)}/runners`

  return {
    getRunners: () => withLoading(api.get<Runner[]>(runners)),
    createRunner: (name: string) =>
      withLoading(api.post<NewRunner>(runners, { name })),
    deleteRunner: (id: string) => withLoading(api.delete(`${runners}/${id}`)),
  }
}
