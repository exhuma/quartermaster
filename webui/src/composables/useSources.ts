// The sources of a space. While one of them is being read, they are asked for
// again every few seconds, so its result appears by itself.

import { onUnmounted, watch } from 'vue'

import { api } from '@/api'
import type { Adapter, Source, SourceChange } from '@/types/source'
import { useLoading } from './useLoading'
import { useRows } from './useRows'

const REFRESH_MS = 3000

const { withLoading } = useLoading()

export function useSources(slug: string) {
  const space = `/api/spaces/${encodeURIComponent(slug)}`
  const { rows, loaded, error, refresh } = useRows(() =>
    api.get<Source[]>(`${space}/sources`)
  )

  let timer: ReturnType<typeof setTimeout> | undefined
  let left = false
  watch(rows, (sources) => {
    clearTimeout(timer)
    if (sources.some(({ activity }) => activity !== 'idle')) {
      timer = setTimeout(poll, REFRESH_MS)
    }
  })
  async function poll(): Promise<void> {
    await refresh()
    // Nothing has changed then, so it would not go on by itself.
    if (error.value && !left) timer = setTimeout(poll, REFRESH_MS)
  }
  onUnmounted(() => {
    left = true
    clearTimeout(timer)
  })

  /** Send a change, then show what came of it. */
  async function change(work: Promise<unknown>): Promise<void> {
    await withLoading(work)
    await refresh()
  }

  return {
    sources: rows,
    loaded,
    error,
    addSource: (adapter: Adapter, source: SourceChange) =>
      change(api.post(`${space}/sources`, { adapter, ...source })),
    changeSource: (id: string, source: SourceChange) =>
      change(api.put(`${space}/sources/${id}`, source)),
    removeSource: (id: string) => change(api.delete(`${space}/sources/${id}`)),
    syncSource: (id: string) =>
      change(api.post(`${space}/sources/${id}/syncs`)),
    orderSources: (order: string[]) =>
      change(api.put(`${space}/source-order`, { order })),
  }
}
