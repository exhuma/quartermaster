// Formatting shared by the views.

/** Return an ISO date or timestamp as a short local date. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return ''
  return new Date(iso).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

/** Return an ISO timestamp as a short local date and time. */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return ''
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}

/** Return names as one phrase of three at most: "Legal, Events and 3 more". */
export function inShort(names: string[]): string {
  const shown = names.slice(0, 3)
  const hidden = names.length - shown.length
  const last = hidden ? `${hidden} more` : shown.pop()
  return shown.length ? `${shown.join(', ')} and ${last}` : (last ?? '')
}

/** Return a field id as words: "software-development" is "software development". */
export function inWords(id: string): string {
  return id.replace(/-/g, ' ')
}

/** Return the kind of work a kit is made for, given its field ids. */
export function fieldsText(ids: string[]): string {
  return ids.length
    ? `Made for ${inShort(ids.map(inWords))}. Agents get it unless their context is about other work.`
    : 'Fits every kind of work.'
}
