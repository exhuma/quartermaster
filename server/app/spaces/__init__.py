"""
Spaces: groups of people, and what they share.

The rules come from the library ``purveyor``, which owns the tables
``purveyor_*``. These modules hand it the callers and the settings, and add
what only this application knows.
"""

from purveyor.spaces import SpacePolicy

#: The kits and prompts of the space reach the agents of whoever has it. The
#: library adds a permission of its own, to manage the space.
READ = "read"

#: The short name of the space for ``QM_KITS_ROOT``.
KITS_ROOT_SPACE = "default"

#: Only admins can use that name: if the setting comes later, everybody gets
#: the kits of its space.
POLICY = SpacePolicy(
    permissions=frozenset({READ}), reserved=frozenset({KITS_ROOT_SPACE})
)

#: Where the runners, which read the sources of spaces, ask for work. The
#: library checks their tokens itself, so nothing of ours stands in front.
RUNNER_PREFIX = "/api/runner"


def is_runner_path(path: str) -> bool:
    """Return whether *path* belongs to the interface for runners."""
    return path.startswith(f"{RUNNER_PREFIX}/")
