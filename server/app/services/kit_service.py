"""
What the REST routes tell about kits and prompts, worded for the web UI.

Every function works on what :mod:`app.visibility` gives the caller of the
request. A kit is named by its plain ``name`` and its ``space`` here, so that a
page can group them; ``address`` is what an agent calls it.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from app.kit_index import BrokenKitError
from app.kits import KitSectionNotFoundError, index_of, kit_info, read_kit
from app.prompt_catalog import PromptNotFoundError
from app.visibility import (
    VisibleCatalog,
    VisibleKit,
    VisiblePrompt,
    visible_catalog,
)


def address(name: str, space: str | None) -> str:
    """Return what to look a kit or prompt up by."""
    return f"{space}/{name}" if space else name


def list_kits() -> list[dict[str, Any]]:
    """
    List the kits the caller sees with compact metadata.

    :returns: List of ``{name, space, address, description, versions,
        latest_version, mandatory, subscriptions, error}``. *subscriptions*
        has ``{space, held}`` for each of the caller's spaces that takes the
        kit from its own space; it is empty when the caller reads that space.
        *error* says why a kit cannot be served; it is ``None`` for one that
        can.
    """
    return [_kit_entry(kit) for kit in visible_catalog().kits]


def _kit_entry(kit: VisibleKit) -> dict[str, Any]:
    info = kit_info(kit)
    return {
        **kit.names,
        "description": info.description,
        "versions": list(info.versions),
        "latest_version": info.latest_version,
        "mandatory": info.mandatory,
        "subscriptions": [asdict(through) for through in info.through],
        "error": info.error,
    }


def get_kit_detail(kit: VisibleKit) -> dict[str, Any]:
    """
    Return the entry of :func:`list_kits` for one kit, and its stored
    ``applicability.json``: ``{}`` without one, or when it is broken.
    """
    try:
        applicability = kit.kit.stored_manifest
    except BrokenKitError:
        applicability = {}
    return {**_kit_entry(kit), "applicability": applicability}


def get_changelog(kit: VisibleKit) -> str:
    """Return the ``CHANGELOG.md`` of a kit, empty if it has none."""
    path = kit.kit.path / "CHANGELOG.md"
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def get_section(
    kit: VisibleKit, version: str, section_id: str
) -> dict[str, Any]:
    """
    Return one section's metadata and body.

    :returns: ``{id, title, gloss, always_load, body}``.
    :raises app.kits.KitVersionNotFoundError: If the kit has no such major.
    :raises KitSectionNotFoundError: If the section id is unknown.
    """
    sections = {s.id: s for s in index_of(kit, version).sections}
    if section_id not in sections:
        raise KitSectionNotFoundError(kit.address, [section_id], [*sections])
    section = sections[section_id]
    return {
        "id": section_id,
        "title": section.title,
        "gloss": section.gloss,
        "always_load": section.always_load,
        "body": read_kit(kit, version, [section_id]),
    }


def list_prompts() -> list[dict[str, Any]]:
    """
    List the prompts the caller sees with compact metadata.

    :returns: List of ``{name, space, address, title, description, error}``.
    """
    return [_prompt_entry(prompt) for prompt in visible_catalog().prompts]


def _prompt_entry(prompt: VisiblePrompt) -> dict[str, Any]:
    text = None if prompt.prompt.error else prompt.prompt.text
    return {
        **prompt.names,
        "title": text.title if text else "",
        "description": text.description if text else "",
        "error": prompt.prompt.error,
    }


def find_prompt(name: str, catalog: VisibleCatalog) -> VisiblePrompt:
    """
    Return the prompt at an address.

    :raises PromptNotFoundError: If the caller sees no prompt there.
    :raises app.catalog.errors.AmbiguousNameError: If several have the name.
    """
    prompt = catalog.find_prompt(name)
    if prompt is None:
        raise PromptNotFoundError(name)
    return prompt


def get_prompt_detail(prompt: VisiblePrompt) -> dict[str, Any]:
    """
    Return the entry of :func:`list_prompts` for one prompt, and its ``body``.

    :raises app.prompt_catalog.PromptValidationError: If it is broken.
    """
    return {**_prompt_entry(prompt), "body": prompt.prompt.text.body}
