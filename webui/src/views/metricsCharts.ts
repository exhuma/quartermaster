// The charts of the Metrics page and the kit history: counts per hour or day.
// Pure functions from API data and theme colours to an ECharts option.

import type { EChartsOption } from 'echarts'

import type {
  KitVersionAdoption,
  MetricsGranularity,
  MetricsMeta,
  MetricsOverview,
  MetricsWindow,
} from '@/types/metrics'

type Colors = Record<string, string>

export const WINDOW_DAYS: Record<MetricsWindow, number> = {
  '24h': 1,
  '7d': 7,
  '30d': 30,
}

const HOUR = 3_600_000
const DAY = 24 * HOUR

/**
 * Return the server's label of every bucket in the window, oldest first.
 *
 * The server leaves out buckets without events. Labels are in UTC:
 * `2026-01-31` per day, `2026-01-31 13:00` per hour.
 */
export function bucketLabels(
  meta: Pick<MetricsMeta, 'window' | 'generated_at' | 'retention_days'>,
  granularity: MetricsGranularity
): string[] {
  const step = granularity === '1h' ? HOUR : DAY
  const days = Math.min(WINDOW_DAYS[meta.window], meta.retention_days)
  const end = meta.generated_at * 1000
  const first = Math.floor((end - days * DAY) / step) * step
  const labels: string[] = []
  for (let time = first; time <= end; time += step) {
    const iso = new Date(time).toISOString()
    labels.push(
      granularity === '1h'
        ? `${iso.slice(0, 13).replace('T', ' ')}:00`
        : iso.slice(0, 10)
    )
  }
  return labels
}

/** Shorten a bucket label: "31 Jan", or the local time for an hour. */
export function shortLabel(label: string): string {
  return label.includes(' ')
    ? new Date(`${label.replace(' ', 'T')}:00Z`).toLocaleTimeString('en-GB', {
        hour: '2-digit',
        minute: '2-digit',
      })
    : new Date(label).toLocaleDateString('en-GB', {
        day: 'numeric',
        month: 'short',
        timeZone: 'UTC',
      })
}

/** Draw one stacked bar per bucket. A single series needs no legend. */
function stackedBars(
  labels: string[],
  series: { name: string; color: string; counts: number[] }[],
  c: Colors
): EChartsOption {
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: c.surface,
      borderColor: c.outline,
      textStyle: { color: c['on-surface'] },
    },
    legend: {
      show: series.length > 1,
      left: 0,
      icon: 'rect',
      itemWidth: 10,
      itemHeight: 10,
      textStyle: { color: c['on-surface'] },
    },
    grid: {
      left: 0,
      // Room for half of the last label.
      right: 12,
      top: series.length > 1 ? 32 : 8,
      bottom: 0,
      containLabel: true,
    },
    xAxis: {
      type: 'category',
      data: labels.map(shortLabel),
      axisLabel: { color: c.secondary },
      axisLine: { lineStyle: { color: c.outline } },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      splitNumber: 3,
      axisLabel: { color: c.secondary },
      splitLine: { lineStyle: { color: c['surface-variant'] } },
    },
    series: series.map(({ name, color, counts }) => ({
      name,
      type: 'bar',
      stack: 'all',
      data: counts,
      barMaxWidth: 24,
      itemStyle: { color },
    })),
  }
}

/** Kit searches per hour or day. */
export function searchesOption(
  { meta, tokens_timeseries: points }: MetricsOverview,
  c: Colors
): EChartsOption {
  const labels = bucketLabels(meta, meta.granularity)
  const counts = new Map(points.map((p) => [p.day, p.resolves]))
  const series = {
    name: 'Searches',
    color: c['chart-1'],
    counts: labels.map((label) => counts.get(label) ?? 0),
  }
  return stackedBars(labels, [series], c)
}

/** How often each version of one kit was served, per hour or day. */
export function versionAdoptionOption(
  adoption: KitVersionAdoption,
  colors: Colors,
  granularity: MetricsGranularity
): EChartsOption {
  const labels = bucketLabels(adoption.meta, granularity)
  const counts = new Map(adoption.buckets.map((b) => [b.day, b.counts]))
  const series = adoption.versions.map((version, i) => ({
    name: version,
    color: colors[`chart-${i + 1}`] ?? colors.outline,
    counts: labels.map((label) => counts.get(label)?.[version] ?? 0),
  }))
  return stackedBars(labels, series, colors)
}
