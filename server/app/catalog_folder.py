"""
The kits and prompts of a folder, and those of a space.

A :class:`CatalogFolder` is what lies in one folder: kits
(:mod:`app.kit_index`), prompts (:mod:`app.prompt_catalog`) and the rules of
its ``catalog.toml`` files (:mod:`app.catalog_rules`), each in any folder
below. A source of a space is such a folder (:mod:`app.spaces.content`), and
the tools for kit authors take one from the command line.

A space can have several sources. :class:`SpaceCatalog` puts them together:
of two kits or prompts with the same name the first one counts, and the rules
of all files hold for the whole space. A kit's domain tags mean the domains
its own space declares.

A :class:`SharedCatalog` is what other spaces get of a space.

Nothing here raises for what somebody wrote into a file. It ends up among the
``problems``, for those who can repair it.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import cached_property
from pathlib import Path

from purveyor.sync.delivery import Problem

from app.catalog_rules import CATALOG_FILENAME, CatalogRules, read_rules
from app.kit_index import (
    ALWAYS_SELECT_HINT,
    IGNORED_KEYS_HINT,
    Kit,
    find_kits,
    is_kit_name,
)
from app.prompt_catalog import PromptFile, find_prompts

_NAMES_SHOWN = 5


def bounded_names(names: Sequence[str]) -> str:
    """
    Join the first five *names*, then say how many more there are.

    :returns: E.g. ``"a, b, c, d, e and 2 more"``.
    """
    shown = ", ".join(names[:_NAMES_SHOWN])
    if len(names) > _NAMES_SHOWN:
        shown += f" and {len(names) - _NAMES_SHOWN} more"
    return shown


class CatalogFolder:
    """
    What one folder holds.

    What is read is kept, so an instance must not outlive a change of the
    files.
    """

    def __init__(self, path: Path) -> None:
        """
        :param path: The folder.
        """
        self.path = path

    @cached_property
    def _found(self) -> tuple[Kit, ...]:
        return tuple(find_kits(self.path))

    @cached_property
    def kits(self) -> tuple[Kit, ...]:
        """The kits, ordered by path; broken ones as well."""
        return tuple(kit for kit in self._found if is_kit_name(kit.name))

    @cached_property
    def prompts(self) -> tuple[PromptFile, ...]:
        """The prompts, ordered by path; broken ones as well."""
        return tuple(find_prompts(self.path))

    @cached_property
    def rules(self) -> tuple[tuple[Path, CatalogRules], ...]:
        """The rules of each ``catalog.toml``, ordered by path."""
        return tuple((path, rules) for path, rules, _ in self._read_rules)

    @cached_property
    def _read_rules(self) -> tuple[tuple[Path, CatalogRules, list[str]], ...]:
        return tuple(
            (path, *read_rules(path))
            for path in sorted(self.path.glob(f"**/{CATALOG_FILENAME}"))
        )

    def where(self, path: Path) -> str:
        """Return *path* as those who wrote the files know it."""
        return path.relative_to(self.path).as_posix()

    @cached_property
    def problems(self) -> tuple[Problem, ...]:
        """What is wrong in the folder by itself."""
        return tuple(self._problems())

    def _problems(self) -> Iterator[Problem]:
        if not self._found and not self.prompts:
            yield Problem(
                code="no_content",
                message="there are no kits or prompts here: a kit is a folder "
                "with v1/instructions/index.toml, a prompt a Markdown file in "
                "a folder 'prompts'",
            )
        for kit in self._found:
            if not is_kit_name(kit.name):
                yield self._problem(
                    "kit_name",
                    kit.path,
                    f"{kit.name!r} cannot be the name of a kit: use lowercase "
                    f"letters and digits in words joined by single hyphens",
                )
                continue
            for version in kit.majors:
                if error := kit.error(version):
                    yield self._problem("broken_kit", kit.path, error, version)
        for prompt in self.prompts:
            if prompt.error:
                yield self._problem("broken_prompt", prompt.path, prompt.error)
        for path, _, messages in self._read_rules:
            for message in messages:
                yield self._problem("catalog_file", path, message)

    def _problem(
        self, code: str, path: Path, message: str, major: str = ""
    ) -> Problem:
        subject = self.where(path / major)
        return Problem(code=code, message=message, subject=subject)


class SpaceCatalog:
    """
    The kits, prompts and rules of a space, from all its folders.
    """

    def __init__(self, folders: Sequence[CatalogFolder]) -> None:
        """
        :param folders: The folders of its sources, the first one first.
        """
        self.folders = tuple(folders)

    @cached_property
    def kits(self) -> dict[str, Kit]:
        """The kits by name, sorted; broken ones as well."""
        found: dict[str, Kit] = {}
        for folder in self.folders:
            for kit in folder.kits:
                found.setdefault(kit.name, kit)
        return dict(sorted(found.items()))

    @cached_property
    def prompts(self) -> dict[str, PromptFile]:
        """The prompts by name, sorted; broken ones as well."""
        found: dict[str, PromptFile] = {}
        for folder in self.folders:
            for prompt in folder.prompts:
                found.setdefault(prompt.name, prompt)
        return dict(sorted(found.items()))

    @cached_property
    def mandatory(self) -> frozenset[str]:
        """The kits that everybody who gets the space must be pointed at."""
        return frozenset(
            name for _, rules in self._rules for name in rules.mandatory
        ).intersection(self.kits)

    @cached_property
    def offered(self) -> dict[str, date | None]:
        """The kits that other spaces may take, with the first day of the
        offer, ``None`` for one that is offered with everything else."""
        days: dict[str, date | None] = {}
        for _, rules in self._rules:
            if rules.offers_all:
                days = dict.fromkeys(self.kits) | days
            for name, day in rules.offer.items():
                days[name] = min(day, days.get(name) or day)
        return {name: days[name] for name in self.kits if name in days}

    @cached_property
    def domains(self) -> dict[str, str]:
        """The domains the space declares, id to description."""
        found: dict[str, str] = {}
        for _, rules in self._rules:
            for domain_id, description in rules.domains.items():
                found.setdefault(domain_id, description)
        return found

    def shared(
        self, taken: Mapping[str, Collection[str] | None]
    ) -> SharedCatalog:
        """
        Return some of the kits for those who are not in the space.

        :param taken: The majors by kit, ``None`` for all of them. A kit that
            is not offered, or has none of its majors, is left out.
        """
        kits = {}
        for name in self.offered:
            if name not in taken:
                continue
            kit, versions = self.kits[name], taken[name]
            if versions is None:
                kits[name] = kit
            elif not kit.majors.keys().isdisjoint(versions):
                kits[name] = kit.only(versions)
        tags = {
            tag
            for kit in kits.values()
            for version in kit.majors
            if kit.error(version) is None
            for tag in kit.index(version).domains
        }
        return SharedCatalog(
            kits=kits,
            mandatory=self.mandatory.intersection(kits),
            domains={i: d for i, d in self.domains.items() if i in tags},
        )

    @property
    def _rules(self) -> Iterator[tuple[Path, CatalogRules]]:
        for folder in self.folders:
            yield from folder.rules

    @cached_property
    def problems(self) -> tuple[tuple[Problem, ...], ...]:
        """
        What the files of the space have wrong in regard to each other, per
        folder: names used twice, and rules about what the space doesn't have.
        """
        return tuple(tuple(self._problems(folder)) for folder in self.folders)

    def _problems(self, folder: CatalogFolder) -> Iterator[Problem]:
        yield from self._twice(folder)
        for path, rules in folder.rules:
            where = folder.where(path)
            unknown = [
                name
                for name in dict.fromkeys((*rules.mandatory, *rules.offer))
                if name not in self.kits
            ]
            if unknown:
                yield Problem(
                    code="unknown_kit",
                    message=f"the space has no kit {bounded_names(unknown)}",
                    subject=where,
                )
            other = [
                domain_id
                for domain_id, description in rules.domains.items()
                if self.domains[domain_id] != description
            ]
            if other:
                yield Problem(
                    code="domain_declared_twice",
                    message=f"another {CATALOG_FILENAME} of the space comes "
                    f"first and describes {bounded_names(other)} differently",
                    subject=where,
                )
        yield from self._without_effect(folder)

    def _twice(self, folder: CatalogFolder) -> Iterator[Problem]:
        for kind, items, known in (
            ("kit", folder.kits, self.kits),
            ("prompt", folder.prompts, self.prompts),
        ):
            for item in items:
                if known[item.name] is not item:
                    yield Problem(
                        code=f"duplicate_{kind}",
                        message=f"another {kind} {item.name!r} of the space "
                        f"comes first, so this one is not used",
                        subject=folder.where(item.path),
                    )

    def _without_effect(self, folder: CatalogFolder) -> Iterator[Problem]:
        """Yield one problem for all undeclared domain tags of a folder, and
        one for all keys nothing reads."""
        tags: dict[str, set[str]] = {}
        keys: dict[str, set[str]] = {}
        for kit in folder.kits:
            if kit.error() is not None or self.kits[kit.name] is not kit:
                continue
            for version in kit.majors:
                if kit.error(version) is None:
                    declared = set(self.domains)
                    unknown = set(kit.index(version).domains) - declared
                    if unknown:
                        tags.setdefault(kit.name, set()).update(unknown)
            if kit.manifest.ignored_keys:
                keys[kit.name] = set(kit.manifest.ignored_keys)
        if tags:
            yield Problem(
                code="unknown_domain",
                message=f"{len(tags)} kit(s) ({bounded_names(sorted(tags))}) "
                f"name domains no {CATALOG_FILENAME} of the space declares: "
                f"{_joined(tags)}; those tags are ignored: declare the domains "
                f"or remove the tags",
            )
        if keys:
            hint = IGNORED_KEYS_HINT
            if "always_select" in _joined(keys).split(", "):
                hint += f"; {ALWAYS_SELECT_HINT}"
            yield Problem(
                code="ignored_keys",
                message=f"applicability.json of {len(keys)} kit(s) "
                f"({bounded_names(sorted(keys))}) has keys with no effect: "
                f"{_joined(keys)}; {hint}",
            )


@dataclass(frozen=True)
class SharedCatalog:
    """
    Some kits of a space, for those who are not in it.

    It has the kits, whether the space marks them as mandatory and the domains
    they are made for. Everything else of the space must not be found here:
    its other kits and domains, its prompts, and its folders, whose further
    files can name any of these.
    """

    kits: Mapping[str, Kit]
    mandatory: frozenset[str]
    domains: Mapping[str, str]
    prompts: Mapping[str, PromptFile] = field(default_factory=dict, init=False)
    folders: tuple[CatalogFolder, ...] = field(default=(), init=False)


def _joined(values: dict[str, set[str]]) -> str:
    return ", ".join(sorted(set().union(*values.values())))


__all__ = [
    "CatalogFolder",
    "SharedCatalog",
    "SpaceCatalog",
    "bounded_names",
]
