// Which groups of the kits list are open and which are shown in full. Kept
// for the visit: leaving the page and coming back finds the list as it was.

import { reactive } from 'vue'

const open = reactive<Record<string, boolean>>({})
const whole = reactive<Record<string, boolean>>({})

export function useKitListState() {
  return {
    /** Whether a group is open; its own default until the user chose. */
    isOpen: (key: string, fallback: boolean) => open[key] ?? fallback,
    setOpen: (key: string, value: boolean) => (open[key] = value),
    isWhole: (key: string) => whole[key] === true,
    showWhole: (key: string) => (whole[key] = true),
  }
}
