"""
The documents kit retrieval (:mod:`app.retrieval`) indexes.

Every kit major the caller may see becomes one document: the kit name, the
major's summary (the ``description`` of its generated ``SKILL.md``) and the
title and gloss of each section. The document also carries what selection
needs besides the text: the manifest flags and the major's domain tags
(:mod:`app.domains`).

Documents are built from the caller's :class:`~app.visibility.VisibleCatalog`,
so a caller only ever retrieves kits they may see. The document names are the
kits' addresses for that caller; the indexed text has the plain kit name, so
it is the same for everybody.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app import domains as domains_mod
from app import kits as kits_mod
from app.catalog.layering import CTX_SUBJECT
from app.mandatory import mandatory_layers
from app.retrieval_index import text_digest

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class KitDocument:
    """
    One kit major as a retrieval document.

    :param name: The kit's address for the caller (``name`` or
        ``team/name``).
    :param version: Major version label.
    :param text: The indexed text: name, summary, section titles and glosses.
    :param summary: The major's ``index.toml`` summary (the skill
        description): returned to the caller and shown to the reranker.
    :param latest_version: The kit's latest major.
    :param mandatory: Whether a company-wide layer or one of the caller's
        teams makes the kit mandatory (:mod:`app.mandatory`): selection
        always lists it.
    :param requires_tools: The manifest ``requires_tools``.
    :param private: Whether the kit comes from the caller's private overlay
        (its embedding is never written to disk).
    :param domains: The major's domain tags that the caller's domain
        registry declares (:mod:`app.domains`); empty for a kit that fits
        every domain.
    """

    name: str
    version: str
    text: str
    summary: str
    latest_version: str
    mandatory: bool
    requires_tools: tuple[str, ...]
    private: bool
    domains: tuple[str, ...] = ()

    @property
    def digest(self) -> str:
        """SHA-256 of :attr:`text`."""
        return text_digest(self.text)


def document_text(
    name: str,
    summary: str,
    sections: Sequence[dict[str, Any]],
    *,
    glosses: bool,
) -> str:
    """
    Compose the retrieval text of one kit major.

    :param name: Kit name; hyphens become spaces so its words are tokens.
    :param summary: The major's summary.
    :param sections: Outline sections (``title`` and ``gloss`` are used).
    :param glosses: Add one ``title: gloss`` line per section.
    :returns: The document text.
    """
    lines = [name.replace("-", " "), summary]
    if glosses:
        lines += [f"{s['title']}: {s['gloss']}" for s in sections]
    return "\n".join(line for line in lines if line)


def build_documents(
    subject: Any = CTX_SUBJECT, *, glosses: bool = True
) -> tuple[list[KitDocument], list[dict[str, str]]]:
    """
    Return one document per kit major the caller can see.

    :param subject: Whose kits (see :func:`app.kits.visible_catalog`).
    :param glosses: Include section titles and glosses in the text.
    :returns: ``(documents, warnings)``; the warnings are the catalog
        warnings of the kit selector (kits skipped for a bad manifest, a
        malformed ``catalog.toml`` part, domain tags the registry does not
        declare, which are left out of the documents).
    """
    catalog = kits_mod.visible_catalog(subject)
    entries, warnings = kits_mod._catalog_entries(subject=catalog)
    registry, problems = domains_mod.load_registry(catalog)
    mandatory = mandatory_layers(catalog)
    by_address = {kit.address: kit for kit in catalog.kits}
    unknown: dict[str, set[str]] = {}
    docs: list[KitDocument] = []
    for info, app in entries:
        kit = by_address[info.name]
        for version in info.versions:
            try:
                outline = kits_mod.read_kit_outline(
                    info.name, version, subject=catalog
                )
            except (
                kits_mod.KitNotFoundError,
                kits_mod.KitVersionNotFoundError,
                ValueError,
                OSError,
            ) as exc:
                logger.warning(
                    "kit %r %s not indexed: %s", info.name, version, exc
                )
                continue
            docs.append(
                KitDocument(
                    name=info.name,
                    version=version,
                    text=document_text(
                        kit.name,
                        str(outline["summary"]),
                        outline["sections"],
                        glosses=glosses,
                    ),
                    summary=str(outline["summary"]),
                    latest_version=info.latest_version,
                    mandatory=info.name in mandatory,
                    requires_tools=tuple(app.requires_tools),
                    private=kit.private,
                    domains=_known_tags(
                        # Another team's unknown tags are its own to fix.
                        None if kit.foreign else info.name,
                        outline["domains"],
                        registry,
                        unknown,
                    ),
                )
            )
    return docs, warnings + domains_mod.catalog_warnings(problems, unknown)


def _known_tags(
    name: str | None,
    tags: Sequence[str],
    registry: Mapping[str, domains_mod.Domain],
    unknown: dict[str, set[str]],
) -> tuple[str, ...]:
    """Return the *tags* the registry declares; record the others under
    *name*, if given, in *unknown*."""
    known = tuple(t for t in tags if t in registry)
    if name is not None and len(known) < len(tags):
        unknown.setdefault(name, set()).update(set(tags) - set(known))
    return known


def served_domains(
    docs: Sequence[KitDocument], pins: Mapping[str, str], subject: Any
) -> dict[str, tuple[str, ...]]:
    """
    Return the domain tags of the major each kit is served at.

    The majors of one kit can be made for different domains, and the caller
    gets one of them (:func:`app.kits.resolve_effective_version`: its pin,
    a profile's, else the unpinned policy). The kit fits the domains of
    that major, so the tags of a major the caller does not get never move
    the kit.

    :param docs: The caller's documents (:func:`build_documents`).
    :param pins: The caller's per-kit major-version pins.
    :param subject: As for :func:`build_documents`.
    :returns: The tags by kit name. A kit whose served major has no
        document is left out.
    """
    majors: dict[str, dict[str, tuple[str, ...]]] = {}
    for doc in docs:
        majors.setdefault(doc.name, {})[doc.version] = doc.domains
    fit: dict[str, tuple[str, ...]] = {}
    for name, tags in majors.items():
        if len(tags) == 1:
            served = next(iter(tags))
        else:
            served = kits_mod.resolve_effective_version(
                name, pins=pins, subject=subject
            ).version
        if served in tags:
            fit[name] = tags[served]
    return fit


__all__ = ["KitDocument", "build_documents", "document_text", "served_domains"]
