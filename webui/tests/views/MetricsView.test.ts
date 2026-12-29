import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api', () => ({
  api: { get: vi.fn() },
  errorMessage: (err: Error) => err.message,
}))

import { api } from '@/api'
import ContextUse from '@/components/metrics/ContextUse.vue'
import { useMetrics } from '@/composables/useMetrics'
import type { MetricsOverview } from '@/types/metrics'
import MetricsView from '@/views/MetricsView.vue'

const get = vi.mocked(api.get)

const kit = (name: string) => ({ name, space: 'crew', address: name })

const overview: MetricsOverview = {
  meta: {
    window: '7d',
    granularity: '1d',
    generated_at: 0,
    retention_days: 30,
    store_enabled: true,
  },
  kit_selection: [
    { ...kit('kit-used'), offered: 5, fetched: 2, fetched_unoffered: 0 },
    { ...kit('kit-missed'), offered: 1, fetched: 3, fetched_unoffered: 3 },
    { ...kit('kit-idle'), offered: 0, fetched: 0, fetched_unoffered: 0 },
  ],
  selection_quality: { linked: 4, recall_proxy: 0.25 },
  kit_followups: {
    mandatory: { sent: 1, listed: 42, opened: 15, maybe_opened: 2 },
    matching: { sent: 19, listed: 70, opened: 7, maybe_opened: 0 },
    unsure: { sent: 0, listed: 0, opened: 0, maybe_opened: 0 },
  },
  context_use: {
    calls: 8,
    given: 6,
    skipped: 0,
    left_out: 4,
    asked_again: 1,
    domains: [{ domain: 'cooking', fits: 1, unclear: 2, left_out: 4 }],
  },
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
    const figures = (await open()).findAll('.figures dd').map((dd) => dd.text())
    expect(figures).toEqual(['8', '50%', '25%', (1234).toLocaleString(), '3'])
  })

  it('lists kits that are never used and kits the search missed', async () => {
    get.mockResolvedValue(overview)
    const lists = (await open()).findAll('ul').map((ul) => ul.text())
    expect(lists).toEqual(['kit-idle', 'kit-missed'])
  })

  it('says how many suggested kits were opened, and what is uncertain', async () => {
    get.mockResolvedValue(overview)
    const view = await open()
    const figures = view.findAll('.group .figure').map((f) => f.text())
    // No line for kits of an unclear field: there were none.
    expect(figures).toEqual(['15 to 17 of 42 opened', '7 of 70 opened'])
    expect(view.text()).toContain('Not included: 20 kits')
  })

  it('shows what contexts left out, per field', async () => {
    get.mockResolvedValue(overview)
    const card = (await open()).findComponent(ContextUse)
    expect(card.findAll('dd').map((dd) => dd.text())).toEqual([
      '6 of 8',
      '4 of 6',
      '1 of 4',
    ])
    expect(card.findAll('td').map((td) => td.text())).toEqual([
      'cooking',
      '1',
      '2',
      '4',
    ])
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
