"""
The preview of what an agent would get for a task: the same selection as the
``resolve_kits`` tool, worded for the web UI.

:func:`app.resolver.preview_kits` selects; this adds, per kit, where it comes
from and which layers make it mandatory for the caller. Nothing is recorded,
and the context, which is private text, is neither stored nor logged.
"""

from __future__ import annotations

from typing import Any

from app import kits as kits_mod
from app.mandatory import mandatory_layers
from app.resolver import preview_kits
from app.services import kit_facts as facts
from app.services.offer_service import offers_for_task


def suggest_kits(task: str, context: str | None = None) -> dict[str, Any]:
    """
    Return the kits the caller's agent would get for *task* and *context*.

    :param task: The work to be done.
    :param context: What the work is about; ``None`` for none.
    :returns: ``{confidence, kits, context, offers}``. *offers* are the kits
        of other teams that would fit too, but that no team of the caller
        subscribes to (:func:`app.services.offer_service.offers_for_task`);
        agents do not hear of them. The rest is that of
        :func:`app.resolver.preview_kits`, each kit with ``source`` and
        ``reason``: ``{task_match, mandatory_by}`` (``mandatory_by`` lists
        the layers that make it mandatory for the caller, see
        :func:`app.services.kit_facts.maker_of`).
    """
    preview = preview_kits(task, context=context)
    catalog = kits_mod.visible_catalog()
    made = mandatory_layers(catalog)
    for entry in preview["kits"]:
        kit = catalog.find(entry["name"])
        entry["reason"] = {
            "task_match": entry.pop("task_match"),
            "mandatory_by": facts.makers_of(
                catalog, made.get(entry["name"], ())
            ),
        }
        entry["source"] = facts.source_of_kit(kit) if kit else None
    return {**preview, "offers": offers_for_task(task, context)}
