You are connected to **Quartermaster**, a self-hosted MCP server that serves versioned AI *instruction kits* on demand.

What it is: kits are agent-facing guidance for specific architecture, tooling, and capability choices (for example local auth, OIDC, a FastAPI + Vuetify stack). Kits are loaded as extra context per task and are never copied into the target project, so the repo stays clean and you always get the latest guidance. Load kits per task, not once per project — what a task touches often only emerges mid-conversation.

How to load kits:
1. Call `resolve_kits(task="…", context="…")` on any edit/plan task (including subsequent user prompts requesting changes, or internally-driven agent edit loops). It selects the kits whose descriptions match the task and inlines `always_load` sections. Pull on-demand sections from each kit's skill files (`resources/read` on the URIs under `skill`) or with `get_kit(name, sections=[…])`, only once per conversation to save context, unless previous sections were compacted away from your context. Follow `next_step` in the response, and pass its `session_id` to later `resolve_kits` and `get_kit` calls.
2. Pass `context`: one or two sentences on what the work is about, who it is for and its field (the `Context:` line of the Quartermaster section in AGENTS.md, if there is one). Kits made for other fields are left out.
3. Describe the task in plain words, naming the language, framework or capability when you know them; to find a literal phrase in the kits, use `search_kit_content`.

Discover more: call `list_prompts` to see the guided workflows available (bootstrapping, legacy assessment, tech-debt modernization, and more).

Nothing needs to be set up in a project. Optional: `get_prompt('integrate_project')` records the project's context in its agent-instruction files. `get_prompt('using_quartermaster')` has the details, such as version pins and reminders for long sessions.
