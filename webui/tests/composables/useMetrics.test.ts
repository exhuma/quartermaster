import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { useMetrics } from '@/composables/useMetrics'

const get = vi.mocked(api.get)
const { overview, error, window, fetchMetrics, setWindow } = useMetrics()

beforeEach(() => {
  get.mockReset()
  overview.value = null
  window.value = '7d'
})

describe('useMetrics', () => {
  it('loads the last 7 days by day', async () => {
    get.mockResolvedValue({ id: 'week' })
    await fetchMetrics()
    expect(get).toHaveBeenCalledWith(
      '/api/metrics/overview?window=7d&granularity=1d'
    )
    expect(overview.value).toEqual({ id: 'week' })
  })

  it('loads the last 24 hours by hour', async () => {
    get.mockResolvedValue({})
    await setWindow('24h')
    expect(get).toHaveBeenCalledWith(
      '/api/metrics/overview?window=24h&granularity=1h'
    )
  })

  it('ignores an answer for a period that is no longer selected', async () => {
    let answerWeek: (value: unknown) => void = () => {}
    get.mockReturnValueOnce(new Promise((resolve) => (answerWeek = resolve)))
    get.mockResolvedValueOnce({ id: 'month' })
    const week = fetchMetrics()
    await setWindow('30d')
    answerWeek({ id: 'week' })
    await week
    expect(overview.value).toEqual({ id: 'month' })
  })

  it('shows an error instead of old figures', async () => {
    get.mockResolvedValueOnce({ id: 'week' })
    await fetchMetrics()
    get.mockRejectedValueOnce(new Error('boom'))
    await setWindow('30d')
    expect(error.value).toBe('boom')
    expect(overview.value).toBeNull()
  })
})
