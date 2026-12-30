"""
The documents kit retrieval (:mod:`app.retrieval`) indexes.

Every kit major the caller may see becomes one document: the kit name, the
major's summary (the ``description`` of its generated ``SKILL.md``) and the
title and gloss of each section. The indexed text has the plain kit name, so
it is the same for everybody.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.kit_index import BrokenKitError, KitIndex
from app.kits import resolve_effective_version, usable_kits
from app.visibility import Domain, VisibleCatalog, VisibleKit

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class KitDocument:
    """
    One kit major as a retrieval document.

    :param kit: The kit.
    :param version: Major version label.
    :param text: The indexed text: name, summary, section titles and glosses.
    :param summary: The major's ``index.toml`` summary (the skill
        description): returned to the caller and shown to the reranker.
    :param domains: What the major is made for
        (:meth:`~app.visibility.VisibleCatalog.domains_of`); empty for a kit
        that fits every domain.
    """

    kit: VisibleKit
    version: str
    text: str
    summary: str
    domains: tuple[Domain, ...] = ()

    @property
    def name(self) -> str:
        """The kit's address for the caller."""
        return self.kit.address


def document_text(name: str, index: KitIndex, *, glosses: bool = True) -> str:
    """
    Compose the retrieval text of one kit major.

    :param name: Kit name; hyphens become spaces so its words are tokens.
    :param index: The index of the major.
    :param glosses: Add one ``title: gloss`` line per section.
    :returns: The document text.
    """
    lines = [name.replace("-", " "), index.summary]
    if glosses:
        lines += [f"{s.title}: {s.gloss}" for s in index.sections]
    return "\n".join(line for line in lines if line)


def build_documents(
    catalog: VisibleCatalog, *, glosses: bool = True
) -> tuple[list[KitDocument], list[dict[str, str]]]:
    """
    Return one document per kit major the caller can see.

    :param catalog: What the caller sees.
    :param glosses: Include section titles and glosses in the text.
    :returns: ``(documents, warnings)``, the warnings as those of
        :func:`app.kits.usable_kits`.
    """
    kits, warnings = usable_kits(catalog)
    docs: list[KitDocument] = []
    for kit in kits:
        for version in kit.kit.majors:
            try:
                index = kit.kit.index(version)
            except BrokenKitError as exc:
                logger.debug("kit %r %s not indexed: %s", kit.key, version, exc)
                continue
            docs.append(
                KitDocument(
                    kit=kit,
                    version=version,
                    text=document_text(kit.name, index, glosses=glosses),
                    summary=index.summary,
                    domains=catalog.domains_of(kit, version),
                )
            )
    return docs, warnings


def served_domains(
    docs: Sequence[KitDocument], pins: Mapping[str, str]
) -> dict[str, tuple[str, ...]]:
    """
    Return the domains of the major each kit is served at.

    The majors of one kit can be made for different domains, and the caller
    gets one of them (:func:`app.kits.resolve_effective_version`: its pin,
    a profile's, else the unpinned policy). The kit fits the domains of
    that major, so the tags of a major the caller does not get never move
    the kit.

    :param docs: The caller's documents (:func:`build_documents`).
    :param pins: The caller's per-kit major-version pins.
    :returns: The ids of the domains by kit address. A kit whose served major
        has no document is left out.
    """
    fit: dict[str, tuple[str, ...]] = {}
    for doc in docs:
        served = resolve_effective_version(doc.kit, pins=pins).version
        if doc.version == served:
            fit[doc.name] = tuple(domain.id for domain in doc.domains)
    return fit


__all__ = ["KitDocument", "build_documents", "document_text", "served_domains"]
