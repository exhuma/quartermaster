"""
Catalog domains: what a catalog's kits are made for.

One deployment may serve kits for several domains, for example application
development and a service provider's network operations, where the same
task ("deploy a new service") needs different kits. Each kit layer may
declare its domains in the ``[domains.<id>]`` tables of its
``catalog.toml`` (:mod:`app.catalog_rules`)::

    [domains.network-operations]
    description = "Operating a service provider's network: routers, ..."

Layers merge in layer order (:mod:`app.catalog.merge`): a later layer, and the
caller's private overlay last, replaces the description of an id an earlier
layer declared. The domains of a team the caller is not in count only as far as
a kit of it they subscribe to is tagged with them, and only when none of the
caller's own layers declares the id
(:attr:`app.visibility.VisibleCatalog.foreign_domains`). A kit major tags itself
with ``domains = ["<id>", ...]`` next to the ``summary`` of its
``instructions/index.toml`` (parsed by :mod:`app.kits`); an untagged kit fits
every domain. Ids are lowercase kebab-case.

Selection matches the caller's context against the domain descriptions
(:mod:`app.domain_matching`) and leaves out the kits made for other domains
only (:mod:`app.context_filter`). A tag no ``catalog.toml`` declares
is ignored there, with one catalog warning; a malformed ``domains`` part
declares nothing, with a warning of its own.
``python -m app.catalog_check`` reports both as errors, and the kit write
path rejects them.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app import kits as kits_mod
from app.catalog.layering import PRIVATE_LAYER_NAME
from app.catalog.merge import scan_layers_merged
from app.catalog_rules import CATALOG_FILENAME

logger = logging.getLogger(__name__)

# Warnings already logged (once per process each).
_logged: set[str] = set()


@dataclass(frozen=True)
class Domain:
    """
    One declared domain.

    :param id: The domain id (lowercase kebab-case).
    :param description: What the domain covers; contexts are matched
        against it.
    :param private: Whether the caller's private overlay declares it (its
        embedding is never written to disk).
    """

    id: str
    description: str
    private: bool = False


def load_registry(subject: Any) -> tuple[dict[str, Domain], list[str]]:
    """
    Return the domains the caller's kit layers declare, merged.

    A malformed ``catalog.toml`` part declares nothing; its problem is
    returned instead of raised, so selection never breaks on it.

    :param subject: Whose view (see :func:`app.kits.visible_catalog`).
    :returns: ``(registry, problems)``: the domains by id, sorted, and what
        is wrong with the ``catalog.toml`` files the caller may know about
        (:attr:`app.visibility.VisibleCatalog.problems`).
    """
    catalog = kits_mod.visible_catalog(subject)
    layers = list(catalog.domain_layers)
    by_root = {layer.path: layer for layer in layers}

    def scan(root: Path) -> dict[str, str]:
        return dict(catalog.rules(by_root[root]).domains)

    registry = {
        domain_id: Domain(domain_id, description, layer == PRIVATE_LAYER_NAME)
        for domain_id, (description, _root, layer) in scan_layers_merged(
            layers, scan
        ).items()
    }
    for domain_id, description in catalog.foreign_domains.items():
        registry[domain_id] = Domain(domain_id, description)
    return dict(sorted(registry.items())), catalog.problems


def load_write_registry(
    root: Path,
) -> tuple[dict[str, Domain], list[str]]:
    """
    Return the domains a kit written into *root* may be tagged with.

    A write is checked against what those who see the target layer have: the
    company-wide layers, plus the layer itself when it is a team's or a
    user's private overlay.

    :param root: The layer root the kit is written into.
    :returns: As for :func:`load_registry`.
    """
    return load_registry(kits_mod.audience_catalog(root))


def catalog_warnings(
    problems: list[str], unknown: Mapping[str, set[str]]
) -> list[dict[str, str]]:
    """
    Return the catalog warnings about domains, each logged once.

    :param problems: Messages of :func:`load_registry`.
    :param unknown: Kit name -> the tags it carries that the registry does
        not declare.
    :returns: One warning per problem, plus one for all unknown tags that
        names up to five kits; ``{"kit": "*", "error": …}`` each.
    """
    messages = list(problems)
    if unknown:
        kits = sorted(unknown)
        tags = sorted({tag for tags in unknown.values() for tag in tags})
        messages.append(
            f"{len(kits)} kit(s) ({kits_mod.bounded_names(kits)}) name "
            f"domains no {CATALOG_FILENAME} declares: {', '.join(tags)}; "
            f"those tags are ignored: declare the domains or remove the tags"
        )
    for message in messages:
        if message not in _logged:
            _logged.add(message)
            logger.warning("%s", message)
    return [{"kit": "*", "error": message} for message in messages]


__all__ = [
    "Domain",
    "catalog_warnings",
    "load_registry",
    "load_write_registry",
]
