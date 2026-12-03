"""
Kits served as Agent Skills over the MCP Skills extension (SEP-2640).

Every major version of every kit a caller can see is served as one skill at
``skill://v<N>/<kit>/``. The kit layout on disk does not change: the skill's
``SKILL.md`` and its section files are generated from the kit on the fly.

- :mod:`app.skills.generate` renders a kit major into skill files (pure,
  deterministic).
- :mod:`app.skills.catalog` resolves the kit majors a caller may see and
  caches each generated skill until its source files change.
- :mod:`app.skills.provider` serves them through FastMCP: ``skills/list``,
  ``skills/get`` and ``resources/read``.
"""
