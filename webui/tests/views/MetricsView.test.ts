import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import { useMetrics } from '@/composables/useMetrics'
import type { MetricsOverview } from '@/types/metrics'
import MetricsView from '@/views/MetricsView.vue'

const get = vi.mocked(api.get)

const overview: MetricsOverview = {
  meta: {
    window: '7d',
    granularity: '1d',
    generated_at: 0,
    retention_days: 30,
    store_enabled: true,
  },
  kit_selection: [
    { kit: 'kit-used', offered: 5, fetched: 2, fetched_unoffered: 0 },
    { kit: 'kit-missed', offered: 1, fetched: 3, fetched_unoffered: 3 },
    { kit: 'kit-idle', offered: 0, fetched: 0, fetched_unoffered: 0 },
  ],
  selection_quality: { linked: 4, recall_proxy: 0.25 },
  tokens_timeseries: [],
  resolve_health: {
    total_calls: 8,
    clarification_rate: 0.5,
    response_tokens_p50: 1234,
  },
  tool_latency: [
    { tool: 'get_kit', calls: 5, errors: 3, p50_ms: 10, p95_ms: 20 },
  ],
}

async function open() {
  const view = mount(MetricsView, {
    global: {
      stubs: {
        BaseChart: true,
        FieldHelp: true,
        RouterLink: { template: '<a><slot /></a>' },
      },
    },
  })
  await flushPromises()
  return view
}

beforeEach(() => {
  get.mockReset()
  useMetrics().overview.value = null
})

describe('MetricsView', () => {
  it('shows the figures of the period', async () => {
    get.mockResolvedValue(overview)
    const figures = (await open()).findAll('dd').map((dd) => dd.text())
    expect(figures).toEqual(['8', '50%', '25%', (1234).toLocaleString(), '3'])
  })

  it('lists kits that are never used and kits the search missed', async () => {
    get.mockResolvedValue(overview)
    const lists = (await open()).findAll('ul').map((ul) => ul.text())
    expect(lists).toEqual(['kit-idle', 'kit-missed'])
  })

  it('says so while it loads', async () => {
    get.mockReturnValue(new Promise(() => {}))
    expect((await open()).text()).toContain('Loading')
  })

  it('says so when loading failed', async () => {
    get.mockRejectedValue(new Error('boom'))
    expect((await open()).text()).toContain('boom')
  })

  it('says so when the server does not record usage', async () => {
    const meta = { ...overview.meta, store_enabled: false }
    get.mockResolvedValue({ ...overview, meta })
    expect((await open()).text()).toContain('does not record usage')
  })

  it('says so when nothing was used', async () => {
    const resolve_health = { ...overview.resolve_health, total_calls: 0 }
    get.mockResolvedValue({ ...overview, resolve_health, tool_latency: [] })
    const view = await open()
    expect(view.text()).toContain('No agent has used this server')
    expect(view.find('ul').exists()).toBe(false)
  })
})
