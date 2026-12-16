"""
Catalog domains: what a catalog's kits are made for.

One deployment may serve kits for several domains, for example application
development and a service provider's network operations, where the same
task ("deploy a new service") needs different kits. Each kit layer may
declare its domains in a ``domains.toml`` at its root::

    [domains.network-operations]
    description = "Operating a service provider's network: routers, ..."

Layers merge in layer order, like kits (:mod:`app.catalog.merge`): a later
layer, and the caller's private overlay last, replaces the description of
an id an earlier layer declared. A kit major tags itself with
``domains = ["<id>", ...]`` next to the ``summary`` of its
``instructions/index.toml`` (parsed by :mod:`app.kits`); an untagged kit
fits every domain. Ids are lowercase kebab-case.

Selection (:mod:`app.retrieval`) matches the caller's context against the
domain descriptions and boosts kits tagged with a matched domain. A tag no
``domains.toml`` declares is ignored there, with one catalog warning; a
malformed ``domains.toml`` declares nothing, with a warning of its own.
``python -m app.catalog_check`` reports both as errors, and the kit write
path rejects them.
"""

import logging
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app import kits as kits_mod
from app.catalog.layering import PRIVATE_LAYER_NAME
from app.catalog.merge import scan_layers_merged
from app.retrieval_index import text_digest

logger = logging.getLogger(__name__)

#: The registry file at the root of a kit layer.
DOMAINS_FILENAME = "domains.toml"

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

    @property
    def text(self) -> str:
        """
        The text a context is matched against: the id's words and the
        description.
        """
        return f"{self.id.replace('-', ' ')}\n{self.description}"

    @property
    def digest(self) -> str:
        """SHA-256 of :attr:`text`."""
        return text_digest(self.text)


def read_domains_file(root: Path) -> dict[str, str]:
    """
    Return the domains one layer root declares.

    :param root: The layer root.
    :returns: ``{id: description}``; empty when the root has no
        ``domains.toml``.
    :raises ValueError: If the file is not valid TOML, ``domains`` is not a
        table, an id is not kebab-case or a domain has no description.
    """
    path = root / DOMAINS_FILENAME
    if not path.is_file():
        return {}
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"not valid TOML: {exc}") from exc
    table = raw.get("domains", {})
    if not isinstance(table, dict):
        raise ValueError("'domains' must be a table of domains")
    declared: dict[str, str] = {}
    for domain_id, entry in table.items():
        kits_mod.validate_domain_id(domain_id, DOMAINS_FILENAME)
        description = (
            entry.get("description") if isinstance(entry, dict) else ""
        )
        if not isinstance(description, str) or not description.strip():
            raise ValueError(
                f"domain {domain_id!r} needs a non-empty 'description'"
            )
        declared[domain_id] = description.strip()
    return declared


def load_registry(subject: Any) -> tuple[dict[str, Domain], list[str]]:
    """
    Return the domains the caller's kit layers declare, merged.

    A malformed ``domains.toml`` declares nothing; its problem is returned
    instead of raised, so selection never breaks on it.

    :param subject: As for :func:`app.kits._caller_layers`: the caller (by
        default from the request), a subject, or ``None`` for the public
        layers only.
    :returns: ``(registry, problems)``: the domains by id, sorted, and one
        message per malformed ``domains.toml`` naming its layer.
    """
    layers = kits_mod._caller_layers(subject)
    names = {layer.path: layer.name for layer in layers}
    problems: list[str] = []

    def scan(root: Path) -> dict[str, str]:
        try:
            return read_domains_file(root)
        except (ValueError, OSError) as exc:
            problems.append(
                f"{DOMAINS_FILENAME} of layer {names[root]!r} is ignored: {exc}"
            )
            return {}

    merged = scan_layers_merged(layers, scan)
    registry = {
        domain_id: Domain(domain_id, description, layer == PRIVATE_LAYER_NAME)
        for domain_id, (description, _root, layer) in merged.items()
    }
    return registry, problems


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
            f"domains no {DOMAINS_FILENAME} declares: {', '.join(tags)}; "
            f"those tags are ignored: declare the domains or remove the tags"
        )
    for message in messages:
        if message not in _logged:
            _logged.add(message)
            logger.warning("%s", message)
    return [{"kit": "*", "error": message} for message in messages]


__all__ = [
    "DOMAINS_FILENAME",
    "Domain",
    "catalog_warnings",
    "load_registry",
    "read_domains_file",
]
