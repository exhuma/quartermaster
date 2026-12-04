import { describe, expect, it } from 'vitest'

import type { KitVersionAdoption, MetricsOverview } from '@/types/metrics'
import {
  bucketLabels,
  searchesOption,
  shortLabel,
  versionAdoptionOption,
} from '@/views/metricsCharts'

const colors = { 'chart-1': 'first', 'chart-2': 'second', outline: 'other' }

const meta = {
  window: '7d' as const,
  granularity: '1d' as const,
  generated_at: Date.UTC(2026, 0, 3, 12) / 1000,
  retention_days: 2,
  store_enabled: true,
}

interface Series {
  name: string
  data: number[]
  itemStyle: { color: string }
}
const seriesOf = (option: { series?: unknown }) => option.series as Series[]

describe('bucketLabels', () => {
  it('covers the window, but no more than the server keeps', () => {
    expect(bucketLabels(meta, '1d')).toEqual([
      '2026-01-01',
      '2026-01-02',
      '2026-01-03',
    ])
  })

  it('names hours like the server', () => {
    const labels = bucketLabels({ ...meta, window: '24h' }, '1h')
    expect(labels[0]).toBe('2026-01-02 12:00')
    expect(labels.at(-1)).toBe('2026-01-03 12:00')
    expect(labels).toHaveLength(25)
  })
})

describe('shortLabel', () => {
  it('keeps the day of the server in every time zone', () => {
    expect(shortLabel('2026-01-31')).toBe('31 Jan')
  })
})

describe('searchesOption', () => {
  it('draws zero for days without searches', () => {
    const overview = {
      meta,
      tokens_timeseries: [{ day: '2026-01-02', resolves: 4 }],
    } as MetricsOverview
    expect(seriesOf(searchesOption(overview, colors))[0].data).toEqual([
      0, 4, 0,
    ])
  })
})

describe('versionAdoptionOption', () => {
  const adoption: KitVersionAdoption = {
    meta: { ...meta, kit: 'kit-a', available_versions: ['v1', 'v2', 'v3'] },
    granularity: '1d',
    versions: ['v1', 'v2', 'v3'],
    buckets: [
      { day: '2026-01-01', counts: { v1: 3 } },
      { day: '2026-01-03', counts: { v1: 1, v2: 2 } },
    ],
  }

  it('draws one series per version', () => {
    const series = seriesOf(versionAdoptionOption(adoption, colors, '1d'))
    expect(series.map((s) => s.name)).toEqual(['v1', 'v2', 'v3'])
    expect(series[0].data).toEqual([3, 0, 1])
    expect(series[1].data).toEqual([0, 0, 2])
  })

  it('uses the neutral colour once the chart colours run out', () => {
    const series = seriesOf(versionAdoptionOption(adoption, colors, '1d'))
    expect(series.map((s) => s.itemStyle.color)).toEqual([
      'first',
      'second',
      'other',
    ])
  })
})
