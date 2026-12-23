// The teams the user is in. Singleton: the navigation and the teams page
// both need them.

import { ref } from 'vue'

import { api, errorMessage } from '@/api'
import type { OwnTeam } from '@/types/team'
import { useLoading } from './useLoading'

const teams = ref<OwnTeam[]>([])
const loaded = ref(false)
const error = ref<string | null>(null)

const { withLoading } = useLoading()

export function useTeams() {
  async function fetchTeams(): Promise<void> {
    error.value = null
    try {
      teams.value = await withLoading(api.get<OwnTeam[]>('/api/teams'))
    } catch (err) {
      error.value = errorMessage(err)
    } finally {
      loaded.value = true
    }
  }

  return { teams, loaded, error, fetchTeams }
}
