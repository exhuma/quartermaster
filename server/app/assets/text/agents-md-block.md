## Quartermaster

When Quartermaster is available, call its `resolve_kits` tool with a
plain-language description of each task as the source of truth for kit
discovery, and pass the context below as `context`: kits made for other
fields are left out. When it matches nothing, add detail to the
description and retry.

Context: <one to three sentences: what this project or team does, its
field, who uses it, and its main stack>
