// Canonical TypeScript types for prompts, the sibling of kits
// (module-vue-vuetify: business-object-typing). A prompt is a single
// unversioned Markdown file: no sections and no versions, unlike a kit.

import type { EntryName } from './kit'

export interface PromptInfo extends EntryName {
  title: string
  description: string
  /** Why it cannot be served; null for a prompt that can. */
  error: string | null
}

export interface PromptDetail extends PromptInfo {
  body: string
}
