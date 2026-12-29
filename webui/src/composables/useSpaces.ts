// The spaces the user is in. Singleton: the list and the invitation page both
// need them.

import { ref } from 'vue'

import { api, errorMessage } from '@/api'
import type { InvitationPreview, Space } from '@/types/space'
import { useLoading } from './useLoading'

const spaces = ref<Space[]>([])
const loaded = ref(false)
const error = ref('')

const { withLoading } = useLoading()

/** Return the name of a space of the user, for its short name. */
export function spaceName(slug: string): string {
  return spaces.value.find((space) => space.slug === slug)?.name ?? slug
}

export function useSpaces() {
  async function fetchSpaces(): Promise<void> {
    error.value = ''
    try {
      spaces.value = await withLoading(api.get<Space[]>('/api/spaces'))
    } catch (err) {
      error.value = errorMessage(err)
    } finally {
      loaded.value = true
    }
  }

  async function createSpace(
    space: Pick<Space, 'slug' | 'name' | 'description'>
  ): Promise<Space> {
    const created = await withLoading(api.post<Space>('/api/spaces', space))
    await fetchSpaces()
    return created
  }

  return {
    spaces,
    loaded,
    error,
    fetchSpaces,
    createSpace,
    // The token stays out of addresses, which servers and browsers record.
    previewInvitation: (token: string) =>
      withLoading(
        api.post<InvitationPreview>('/api/invitation-previews', { token })
      ),
    acceptInvitation: (token: string) =>
      withLoading(api.post<Space>('/api/memberships', { token })),
  }
}
