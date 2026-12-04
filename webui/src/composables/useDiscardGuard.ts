// Asks before navigation throws away an open editing form.

import type { Ref } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'

export function useDiscardGuard(editing: Ref<boolean>): void {
  const guard = () =>
    !editing.value || window.confirm('Leave without saving your changes?')
  onBeforeRouteUpdate(guard)
  onBeforeRouteLeave(guard)
}
