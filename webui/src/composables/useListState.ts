// Which groups of a list are open and which are shown in full. Kept for the
// visit: leaving the page and coming back finds the list as it was.

import { reactive } from 'vue'

const closed = reactive<Record<string, boolean>>({})
const whole = reactive<Record<string, boolean>>({})

export function useListState() {
  return {
    isOpen: (key: string) => !closed[key],
    setOpen: (key: string, open: boolean) => (closed[key] = !open),
    isWhole: (key: string) => whole[key] === true,
    showWhole: (key: string) => (whole[key] = true),
  }
}
