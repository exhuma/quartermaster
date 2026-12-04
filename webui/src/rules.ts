// Validation rules shared by the forms.

/** Accept the names the server accepts for kits, sections and prompts. */
export function nameRule(value: string): true | string {
  return (
    /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(value) ||
    'Lowercase words joined by hyphens'
  )
}
