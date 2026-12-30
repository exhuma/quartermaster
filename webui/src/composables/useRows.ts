// The rows of a list section, read from the server when it is shown.

import { onMounted, ref, shallowRef } from 'vue'

import { errorMessage } from '@/api'

export function useRows<Row>(read: () => Promise<Row[]>) {
  const rows = shallowRef<Row[]>([])
  const loaded = ref(false)
  const error = ref('')

  /** Read them again. What is shown stays when that fails. */
  async function refresh(): Promise<void> {
    error.value = ''
    try {
      rows.value = await read()
      loaded.value = true
    } catch (err) {
      error.value = errorMessage(err)
    }
  }

  onMounted(refresh)
  return { rows, loaded, error, refresh }
}
