// What the server recorded about the use of the catalog in a period.

import { ref } from 'vue'

import { api, errorMessage } from '@/api'
import type { MetricsOverview, MetricsWindow } from '@/types/metrics'
import { useLoading } from './useLoading'

const overview = ref<MetricsOverview | null>(null)
const error = ref<string | null>(null)
const window = ref<MetricsWindow>('7d')

const { withLoading } = useLoading()

/** Read the figures of one period. */
export function getOverview(period: MetricsWindow): Promise<MetricsOverview> {
  const granularity = period === '24h' ? '1h' : '1d'
  return api.get<MetricsOverview>(
    `/api/metrics/overview?window=${period}&granularity=${granularity}`
  )
}

export function useMetrics() {
  /** Load the selected period. The previous figures stay until it arrives. */
  async function fetchMetrics(): Promise<void> {
    const requested = window.value
    error.value = null
    try {
      const loaded = await withLoading(getOverview(requested))
      if (requested === window.value) overview.value = loaded
    } catch (err) {
      if (requested !== window.value) return
      overview.value = null
      error.value = errorMessage(err)
    }
  }

  async function setWindow(next: MetricsWindow): Promise<void> {
    window.value = next
    await fetchMetrics()
  }

  return { overview, error, window, fetchMetrics, setWindow }
}
