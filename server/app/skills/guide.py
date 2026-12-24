"""
The built-in skill on how to use Quartermaster.

The server instructions hold only the routine, because clients cut long ones.
The details are one canned prompt, ``using_quartermaster``: agents that read
resources get it as a skill, the others through the ``get_prompt`` tool.
"""

from fastmcp.skills import Skill

from app.prompts import get_canned_prompt

GUIDE_SKILL_NAME = "using-quartermaster"


def guide_skill() -> Skill:
    """Return the ``using_quartermaster`` prompt as a skill."""
    guide = get_canned_prompt("using_quartermaster")
    return Skill(
        name=GUIDE_SKILL_NAME,
        description=guide["intent"],
        instructions=guide["prompt_template"],
    )
