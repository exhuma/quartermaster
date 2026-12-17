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
domain descriptions (:func:`match_domains`) and boosts the kits tagged with
a matched domain and the untagged ones. A tag no ``domains.toml`` declares
is ignored there, with one catalog warning; a malformed ``domains.toml``
declares nothing, with a warning of its own.
``python -m app.catalog_check`` reports both as errors, and the kit write
path rejects them.
"""

import logging
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app import kits as kits_mod
from app.catalog.layering import PRIVATE_LAYER_NAME
from app.catalog.merge import scan_layers_merged
from app.config import KitLayerConfig
from app.domain_ids import validate_domain_id
from app.retrieval_index import bm25_index, cosines, text_digest, tokenize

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


@dataclass(frozen=True)
class MatchRule:
    """
    When a context matches a domain by embeddings.

    A domain matches when its cosine similarity to the context reaches
    *min_score* and lies at most *max_gap* below the best domain's. The
    floor leaves a context that fits no domain unmatched; the gap holds a
    context to the domain it fits best, or to several that it fits about
    equally well.

    :param min_score: The cosine similarity a matched domain reaches.
    :param max_gap: How far a matched domain's cosine similarity may lie
        below the best domain's (``0``: the best domain only).
    """

    min_score: float
    max_gap: float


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
        validate_domain_id(domain_id, DOMAINS_FILENAME)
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
    return _registry_of(kits_mod._caller_layers(subject))


def load_write_registry(
    root: Path | None,
) -> tuple[dict[str, Domain], list[str]]:
    """
    Return the domains a kit written into *root* may be tagged with.

    A write is checked against the catalog it lands in: the public layers,
    plus *root* itself when it is none of them (a user's private overlay,
    whose ``domains.toml`` declares domains for that user's kits). The
    request identity plays no part, so a REST write, which carries none,
    sees the owner's domains too.

    :param root: The root the kit is written into; ``None`` for its owning
        public layer.
    :returns: As for :func:`load_registry`.
    """
    layers = kits_mod._caller_layers(None)
    public = {layer.path.resolve() for layer in layers}
    if root is not None and root.resolve() not in public:
        layers.append(
            KitLayerConfig(name=PRIVATE_LAYER_NAME, path=root, readonly=False)
        )
    return _registry_of(layers)


def _registry_of(
    layers: list[KitLayerConfig],
) -> tuple[dict[str, Domain], list[str]]:
    """Merge the ``domains.toml`` of *layers* (see :func:`load_registry`)."""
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


def match_domains(
    context: str,
    domains: Sequence[Domain],
    *,
    rule: MatchRule,
    embedder: Any = None,
    cache_dir: Path | None = None,
) -> dict[str, float]:
    """
    Return the domains a caller's *context* describes.

    With an embedder, *rule* decides on the cosine similarity of the
    context to each domain's :attr:`Domain.text`. Without one, or when
    embedding fails, keywords decide: the domain with the best BM25 score
    matches (all of them on a tie), if the context shares a keyword with
    it.

    :param context: What the project or team the task is for does.
    :param domains: The domains to match.
    :param rule: When a domain matches by embeddings.
    :param embedder: An embedder, or ``None`` for keywords alone.
    :param cache_dir: The embeddings cache directory (needed with an
        embedder).
    :returns: ``{id: score}``, best first: the cosine similarity, or the
        BM25 score without embeddings; empty when nothing matches.
    """
    if not domains or not context.strip():
        return {}
    scores = None
    if embedder is not None and cache_dir is not None:
        try:
            scores = cosines(embedder, context, domains, cache_dir)
        except Exception as exc:  # noqa: BLE001 - must never break selection
            logger.warning("domain matching failed, keywords only: %s", exc)
    if scores is not None:
        keep = (scores >= rule.min_score) & (
            scores >= scores.max() - rule.max_gap
        )
    else:
        query = tokenize([context])[0]
        scores = (
            np.asarray(bm25_index(domains).get_scores(query))
            if query
            else np.zeros(len(domains))
        )
        keep = (scores > 0) & (scores == scores.max())
    matched = sorted(
        (-float(scores[i]), d.id) for i, d in enumerate(domains) if keep[i]
    )
    return {domain_id: round(-score, 4) for score, domain_id in matched}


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
    "MatchRule",
    "catalog_warnings",
    "load_registry",
    "load_write_registry",
    "match_domains",
    "read_domains_file",
]
