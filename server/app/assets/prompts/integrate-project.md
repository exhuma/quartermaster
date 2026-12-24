Record the context of this project for Quartermaster in its agent instructions, or upgrade an older Quartermaster section. The section is optional: agents get the routine from the server and work the context out by themselves. It helps when they get the context wrong, or when a client does not pass server instructions on to the agent. Follow these steps. Without a repository (a chat agent, a scheduled job), show the person the section with the `Context:` line filled in and ask them to add it to your system or project instructions; change no files.

1. Find the agent-instruction files in the project root: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.cursorrules`, `.windsurfrules`, `.github/copilot-instructions.md`. Skip a file whose only content is an include of another file (for example `@AGENTS.md`); the included file is the one to change.
2. In each file, look for an existing Quartermaster section in any form: a `## Quartermaster` or "instruction kits" heading, or a paragraph that names Quartermaster, `resolve_kits`, `select_kits`, `list_available_traits`, "trait vocabulary" or `instructions-exhuma`.
3. Infer the context from the repository (README, manifests, existing instructions): one to three sentences on what the project or team does, its field, who uses it and its main stack.
4. Prepare the canonical section below with the `Context:` line filled in. If the file has a Quartermaster section, replace its old canonical paragraph with this section and keep the lines that are specific to this project; ask before removing any of them. If it has none, add the section near the top, after any preamble. If no instruction file exists, offer the person a choice among the files in step 1 and create the one they pick.
5. Show the person the resulting change and write it only after their OK. When no person can answer, change nothing and pass the inferred context as `context` to `resolve_kits`.
6. Never add a second block to a file. Confirm which files changed.

The canonical section:

```md
{{AGENTS_MD_BLOCK}}
```
