// Human descriptions for the kit-metadata editor fields, surfaced as (i)
// tooltips next to each input. Sourced from the authoritative dataclass
// docstrings in `server/app/kits.py` (KitApplicability / KitSection), plus the
// kit-authoring rules in CLAUDE.md / `.ai/rules.md`. Keep these in sync if
// those definitions change.

// applicability.json fields (optional; kits are selected by their summary).
export const applicabilityHelp = {
  always_select:
    'Append this kit to every resolve_kits answer, after the kits that ' +
    'match the task. Only for kits that apply to any task and that no task ' +
    'description would match.',
  requires_tools:
    'Opaque IDs of the tools an agent needs to act on this kit (e.g. ' +
    "'mail.send'). Returned with the kit; the platform maps them to its " +
    'own tools.',
} as const

// index.toml section fields (instruction structure).
export const sectionHelp = {
  id:
    "Stable section identifier — the Markdown file's stem (e.g. " +
    "'invariant'). Used in URLs and to request a single section. Lowercase " +
    'words joined by hyphens; fixed after creation.',
  title: 'Human-readable section heading, shown in the outline and the list.',
  gloss:
    'One-line summary shown in the kit outline. Write a self-contained ' +
    'sentence — not a cut of the body — and keep it to one line ' +
    '(≤ ~100 characters).',
  always_load:
    'When on, this section holds core invariants an agent should always ' +
    'pull into context (e.g. prohibited patterns), even when not requested.',
  body: "The section's Markdown content — the actual agent-facing guidance.",
} as const
