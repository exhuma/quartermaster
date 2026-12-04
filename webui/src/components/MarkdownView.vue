<script setup lang="ts">
// Renders a markdown string as formatted HTML (headings, lists, fenced code,
// links). Used for kit changelogs and kit section bodies, which are authored
// as full block markdown and were previously shown as raw <pre> text.
//
// Safety: markdown-it runs with `html: false`, so raw HTML in the source is
// escaped rather than emitted, and its default `validateLink` blocks
// dangerous URL schemes (javascript:, data:, vbscript:). That makes the
// rendered output safe to inject via v-html without a separate sanitizer.
import MarkdownIt from 'markdown-it'
import { computed } from 'vue'

const props = defineProps<{
  source: string | null | undefined
  /** Render a single line of text, without paragraphs. */
  inline?: boolean
}>()

// A single shared parser instance; markdown-it is stateless across render().
const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: false,
})

// Open links in a new tab safely (rel guards against reverse-tabnabbing).
const defaultLinkOpen =
  md.renderer.rules.link_open ??
  ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options))
md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  tokens[idx].attrSet('target', '_blank')
  tokens[idx].attrSet('rel', 'noopener noreferrer')
  return defaultLinkOpen(tokens, idx, options, env, self)
}

const html = computed(() => {
  const source = props.source ?? ''
  return props.inline ? md.renderInline(source) : md.render(source)
})
</script>

<template>
  <!-- eslint-disable-next-line vue/no-v-html -- output is markdown-it with
       html:false + link validation; see the component comment. -->
  <component
    :is="inline ? 'span' : 'div'"
    class="markdown-body"
    v-html="html"
  />
</template>

<style scoped>
.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3),
.markdown-body :deep(h4) {
  font-weight: 600;
  line-height: 1.3;
  margin: 1rem 0 0.5rem;
}

.markdown-body :deep(h1) {
  font-size: 1.15rem;
}

.markdown-body :deep(h2) {
  font-size: 1.15rem;
}

.markdown-body :deep(h3) {
  font-size: 1rem;
}

.markdown-body :deep(p),
.markdown-body :deep(ul),
.markdown-body :deep(ol) {
  margin: 0.5rem 0;
}

.markdown-body :deep(:first-child) {
  margin-top: 0;
}

.markdown-body :deep(:last-child) {
  margin-bottom: 0;
}

.markdown-body :deep(code) {
  font-size: 0.85em;
}

.markdown-body :deep(pre) {
  background: rgb(var(--v-theme-surface));
  border: 1px solid rgb(var(--v-border-color));
  border-radius: 4px;
  padding: 10px 12px;
  overflow-x: auto;
}

.markdown-body :deep(a) {
  color: rgb(var(--v-theme-primary));
}

.markdown-body :deep(blockquote) {
  border-left: 2px solid rgb(var(--v-border-color));
  padding-left: 1rem;
  margin: 0.5rem 0;
}
</style>
