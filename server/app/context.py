"""
The context a ``resolve_kits`` call selects with.

An agent passes a short ``context`` (what its project or team does); a
deployment can also map a token claim to a default context
(``QM_CONTEXT_PROFILES_FILE``). :func:`effective_context` combines both into
the one text selection sees and says where it came from. The text is treated
like the task text: never logged, stored or used as a metric label.
"""

from __future__ import annotations

from typing import Literal

from app.config import get_settings
from app.identity import current_claims

ContextSource = Literal["none", "agent", "profile", "both"]


def profile_context() -> str | None:
    """
    Return the default context of the caller's matching profile.

    The first profile whose claim matches the caller's token wins. Settings
    access is tolerant of an unconfigured environment (no profile).

    :returns: The profile's context, or ``None`` when none applies.
    """
    try:
        profiles = get_settings().context_profiles
    except Exception:  # noqa: BLE001 - unconfigured env: no default
        return None
    claims = current_claims()
    return next((p.context for p in profiles if p.matches(claims)), None)


def effective_context(
    agent_context: str | None,
) -> tuple[str | None, ContextSource]:
    """
    Combine the profile default and the agent's context.

    :param agent_context: The ``context`` the agent passed; blank is none.
    :returns: ``(text, source)``. *text* is the profile context, a blank
        line, then the agent's (``None`` when both are missing); *source*
        is ``"none"``, ``"agent"``, ``"profile"`` or ``"both"``.
    """
    agent = (agent_context or "").strip()
    profile = profile_context()
    if agent and profile:
        return f"{profile}\n\n{agent}", "both"
    if agent:
        return agent, "agent"
    if profile:
        return profile, "profile"
    return None, "none"
