import { describe, expect, it } from 'vitest'

import {
  bucketToEpochMs,
  catalogGrowthOption,
  fetchRankOption,
  formatBucketUTC,
  heatmapOption,
  kitSelectionOption,
  tokensOption,
  withChartTheme,
} from '@/views/metricsCharts'
import type { CatalogGrowth, KitSelection, TokenPoint } from '@/types/metrics'

// A two-day bundle: delivery on day 1 only, so day 2 plots as 0.
const growth: CatalogGrowth = {
  catalog: [
    { day: '2026-01-01', total_tokens: 140, always_load_tokens: 14 },
    { day: '2026-01-02', total_tokens: 180, always_load_tokens: 18 },
  ],
  delivered: [{ day: '2026-01-01', tokens: 30 }],
}

// Series data are [epochMs, value] pairs on the time axis. These helpers pull
// the value component (and the x component) back out for assertions.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const pairs = (opt: any, name: string): [number, number][] =>
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  opt.series.find((s: any) => s.name === name).data
const values = (opt: unknown, name: string): number[] =>
  pairs(opt, name).map((d) => d[1])

const colors = ['#c0', '#c1', '#c2']

describe('bucketToEpochMs', () => {
  it('parses hourly UTC buckets', () => {
    expect(bucketToEpochMs('2026-07-02 13:00')).toBe(Date.UTC(2026, 6, 2, 13))
  })

  it('parses daily UTC buckets to midnight UTC', () => {
    expect(bucketToEpochMs('2026-07-02')).toBe(Date.UTC(2026, 6, 2))
  })
})

describe('formatBucketUTC', () => {
  it('renders the hour for hourly granularity in UTC', () => {
    expect(formatBucketUTC(Date.UTC(2026, 6, 2, 13), '1h')).toBe('Jul 02 13:00')
  })

  it('renders only the date for daily granularity', () => {
    expect(formatBucketUTC(Date.UTC(2026, 6, 2), '1d')).toBe('Jul 02')
  })
})

describe('tokensOption', () => {
  // A two-day hourly fixture: a category axis would strip the date and
  // collapse missing hours. A real time axis must keep them ordered and dated.
  const points: TokenPoint[] = [
    { day: '2026-07-01 23:00', resolves: 1, mean_tokens: 10, max_tokens: 10 },
    { day: '2026-07-02 00:00', resolves: 2, mean_tokens: 20, max_tokens: 25 },
    { day: '2026-07-02 01:00', resolves: 1, mean_tokens: 30, max_tokens: 30 },
  ]
  const cols = { primary: '#111', secondary: '#222' }
  const bounds = { min: Date.UTC(2026, 6, 1, 23), max: Date.UTC(2026, 6, 2, 1) }

  it('builds a time axis spanning the given bounds', () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const opt = tokensOption(points, cols, '1h', bounds) as any
    expect(opt.xAxis.type).toBe('time')
    expect(opt.xAxis.min).toBe(bounds.min)
    expect(opt.xAxis.max).toBe(bounds.max)
  })

  it('plots the mean and the largest response per bucket in time order', () => {
    const opt = tokensOption(points, cols, '1h', bounds)
    expect(pairs(opt, 'Mean per resolve')).toEqual([
      [Date.UTC(2026, 6, 1, 23), 10],
      [Date.UTC(2026, 6, 2, 0), 20],
      [Date.UTC(2026, 6, 2, 1), 30],
    ])
    expect(values(opt, 'Largest response')).toEqual([10, 25, 30])
  })

  it('works without bounds (empty data)', () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const opt = tokensOption([], cols, '1d') as any
    expect(opt.xAxis.type).toBe('time')
    expect(opt.xAxis.min).toBeUndefined()
    expect(opt.series[0].data).toEqual([])
  })
})

describe('kitSelectionOption', () => {
  const rows: KitSelection[] = [
    { kit: 'kit-a', offered: 5, fetched: 3, fetched_unoffered: 1 },
    { kit: 'kit-idle', offered: 0, fetched: 0, fetched_unoffered: 0 },
  ]
  const cols = { primary: '#1', success: '#2', error: '#3' }

  it('keeps the most-offered kit on top of the category axis', () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const opt = kitSelectionOption(rows, cols) as any
    expect(opt.yAxis.data).toEqual(['kit-idle', 'kit-a'])
  })

  it('splits fetches into after-an-offer and not-offered', () => {
    const opt = kitSelectionOption(rows, cols)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const bars = (name: string) => pairs(opt, name) as any[] as number[]
    expect(bars('Offered')).toEqual([0, 5])
    expect(bars('Fetched after an offer')).toEqual([0, 2])
    expect(bars('Fetched, not offered')).toEqual([0, 1])
  })
})

describe('fetchRankOption', () => {
  it('plots offered fetches per rank in the order given', () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const opt = fetchRankOption({ '1': 4, '2': 1, always: 2 }, {}) as any
    expect(opt.xAxis.data).toEqual(['1', '2', 'always'])
    expect(opt.series[0].data).toEqual([4, 1, 2])
  })
})

describe('catalogGrowthOption', () => {
  const ms1 = Date.UTC(2026, 0, 1)
  const ms2 = Date.UTC(2026, 0, 2)

  it('plots catalog and response tokens per day', () => {
    const opt = catalogGrowthOption(growth, colors, '1d')

    // Exactly two series on a time axis.
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect((opt.series as any[]).length).toBe(2)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect((opt.xAxis as any).type).toBe('time')
    // x components are the UTC epoch ms of each day, ascending.
    expect(pairs(opt, 'Catalog').map((d) => d[0])).toEqual([ms1, ms2])
    expect(values(opt, 'Catalog')).toEqual([140, 180])
    expect(values(opt, 'Response tokens')).toEqual([30, 0])
  })

  it('spans the given time bounds', () => {
    const bounds = { min: ms1, max: ms2 }
    const opt = catalogGrowthOption(growth, colors, '1d', bounds)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect((opt.xAxis as any).min).toBe(ms1)
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect((opt.xAxis as any).max).toBe(ms2)
  })
})

import { versionAdoptionOption } from '@/views/metricsCharts'
import type { KitVersionAdoption } from '@/types/metrics'

describe('versionAdoptionOption', () => {
  const colors = {
    primary: '#1',
    info: '#2',
    success: '#3',
    warning: '#4',
    secondary: '#5',
    error: '#6',
  }

  const adoption: KitVersionAdoption = {
    meta: {
      kit: 'kit-alpha',
      window: '30d',
      granularity: '1d',
      generated_at: 0,
      retention_days: 7,
      store_enabled: true,
      available_versions: ['v1', 'v2'],
    },
    granularity: '1d',
    versions: ['v1', 'v2'],
    buckets: [
      { day: '2026-01-01', counts: { v1: 3, v2: 0 } },
      { day: '2026-01-02', counts: { v1: 1, v2: 2 } },
    ],
  }

  it('builds one stacked area series per version', () => {
    const opt = versionAdoptionOption(adoption, colors, '1d')
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const series = opt.series as any[]
    expect(series.map((s) => s.name)).toEqual(['v1', 'v2'])
    expect(series.every((s) => s.stack === 'uses')).toBe(true)
    expect(series.every((s) => s.areaStyle)).toBeTruthy()
    // v2 counts across the two buckets (missing → 0).
    expect(series[1].data.map((d: [number, number]) => d[1])).toEqual([0, 2])
  })

  it('renders empty (no series) when there is no data', () => {
    const empty: KitVersionAdoption = {
      ...adoption,
      versions: [],
      buckets: [],
    }
    const opt = versionAdoptionOption(empty, colors, '1d')
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect((opt.series as any[]).length).toBe(0)
  })
})

describe('withChartTheme', () => {
  // A theme colour record with the tokens the chrome sources.
  const theme = {
    primary: '#e9c176',
    secondary: '#b7c8dd',
    'on-surface': '#d4e4fa',
    'on-surface-variant': '#d1c5b4',
    outline: '#9a8f80',
    'outline-variant': '#4e4639',
  }

  it('colours legend text and axis chrome from the theme', () => {
    const themed = withChartTheme(
      tokensOption([], theme, '1d'),
      theme
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
    ) as any
    expect(themed.textStyle.color).toBe('#d4e4fa')
    expect(themed.legend.textStyle.color).toBe('#d4e4fa')
    expect(themed.xAxis.axisLabel.color).toBe('#d1c5b4')
    expect(themed.yAxis.axisLabel.color).toBe('#d1c5b4')
    expect(themed.yAxis.axisLine.lineStyle.color).toBe('#9a8f80')
  })

  it('preserves existing per-element styles (formatter, name)', () => {
    const themed = withChartTheme(
      tokensOption([], theme, '1h'),
      theme
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
    ) as any
    // The tokens chart names its y-axis and keeps its legend entries.
    expect(themed.yAxis.name).toBe('tokens')
    expect(themed.legend.data).toContain('Mean per resolve')
    // The x-axis formatter (UTC bucket labels) survives decoration.
    expect(typeof themed.xAxis.axisLabel.formatter).toBe('function')
  })

  it('themes the heatmap visualMap gradient labels', () => {
    const heat = { kits: ['a', 'b'], cells: [{ x: 0, y: 1, value: 0.5 }] }
    const themed = withChartTheme(
      heatmapOption(heat, theme, 'structural'),
      theme
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
    ) as any
    expect(themed.visualMap.textStyle.color).toBe('#d1c5b4')
  })
})
