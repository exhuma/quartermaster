"""
The kits and prompts of a source, and those of a space.

A :class:`SourceCatalog` is what the files of one source make up: kits
(:mod:`app.kit_index`), prompts (:mod:`app.prompt_catalog`) and the rules of
its ``catalog.toml`` files (:mod:`app.catalog_rules`), each in any folder. The
tools for kit authors build one from a plain folder (:mod:`app.folder_files`).

A space can have several sources. :class:`SpaceCatalog` puts them together:
of two kits or prompts with the same name the first one counts, and the rules
of all files hold for the whole space. A kit's domain tags mean the domains
its own space declares.

A :class:`SharedCatalog` is what other spaces get of a space.

Nothing here raises for what somebody wrote into a file. It ends up among the
``problems``, for those who can repair it.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import cached_property
from sys import getsizeof

from purveyor.sync.delivery import Problem

from app.catalog_files import (
    SourceFile,
    UnreadableFileError,
    by_folder,
    limit_parsed,
    named,
    read_text,
)
from app.catalog_rules import CATALOG_FILENAME, CatalogRules, read_rules
from app.kit_index import (
    ALWAYS_SELECT_HINT,
    IGNORED_KEYS_HINT,
    Kit,
    find_kits,
    is_kit_name,
    nameless_majors,
)
from app.prompt_catalog import PromptFile, find_prompts

#: Tasks to evaluate the kits with (:mod:`app.eval.corpus`).
AUTHOR_CASES_FILENAME = "eval-cases.yaml"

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


@dataclass(frozen=True)
class CasesFile:
    """
    An ``eval-cases.yaml``, not parsed yet.

    :param path: Its path in the source.
    :param text: Its text, ``None`` if it cannot be read.
    :param error: Why it cannot be read.
    """

    path: str
    text: str | None
    error: str = ""


def _read_cases(file: SourceFile) -> CasesFile:
    try:
        return CasesFile(file.path, read_text(file))
    except UnreadableFileError as exc:
        return CasesFile(file.path, None, str(exc))


class SourceCatalog:
    """
    What the files of one source make up.

    All text is read at once, and no file is needed later. Kits, prompts and
    rules are ordered by path, and broken ones are there as well.
    """

    def __init__(self, files: Iterable[SourceFile]) -> None:
        """
        :param files: All files of the source. Those that are no part of a
            catalog are ignored.
        """
        folders = limit_parsed(by_folder(files))
        self._found = tuple(find_kits(folders))
        self._nameless = tuple(nameless_majors(folders))
        self.kits = tuple(kit for kit in self._found if is_kit_name(kit.name))
        self.prompts = tuple(find_prompts(folders))
        self._read_rules = tuple(
            (file.path, *read_rules(file))
            for file in named(folders, CATALOG_FILENAME)
        )
        self.rules = tuple((path, rules) for path, rules, _ in self._read_rules)
        self.cases = tuple(
            _read_cases(file) for file in named(folders, AUTHOR_CASES_FILENAME)
        )

    @cached_property
    def size(self) -> int:
        """The bytes of memory that the text takes. All the rest is small in
        comparison."""
        return sum(map(getsizeof, self._texts()))

    def _texts(self) -> Iterator[str]:
        for kit in self._found:
            yield kit.changelog or ""
            for major in kit.majors.values():
                for section in major.index.sections if major.index else ():
                    yield from (section.text, section.title, section.gloss)
        for prompt in self.prompts:
            if not prompt.error:
                yield prompt.text.body
        for cases in self.cases:
            yield cases.text or ""

    @cached_property
    def problems(self) -> tuple[Problem, ...]:
        """What is wrong in the source by itself."""
        return tuple(self._problems())

    def _problems(self) -> Iterator[Problem]:
        for path in self._nameless:
            yield self._problem(
                "kit_name",
                path,
                "this kit has no name, so nobody gets it: move it into a "
                "folder with the name of the kit",
            )
        if not self._found and not self._nameless and not self.prompts:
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
                    yield self._problem(
                        "broken_kit", f"{kit.path}/{version}", error
                    )
        for prompt in self.prompts:
            if prompt.error:
                yield self._problem("broken_prompt", prompt.path, prompt.error)
        for path, _, messages in self._read_rules:
            for message in messages:
                yield self._problem("catalog_file", path, message)
        for cases in self.cases:
            if cases.error:
                yield self._problem(
                    "cases_file",
                    cases.path,
                    f"the file is ignored: it {cases.error}",
                )

    @staticmethod
    def _problem(code: str, path: str, message: str) -> Problem:
        return Problem(code=code, message=message, subject=path)


class SpaceCatalog:
    """
    The kits, prompts and rules of a space, from all its sources.
    """

    def __init__(self, sources: Sequence[SourceCatalog]) -> None:
        """
        :param sources: Its sources, the first one first.
        """
        self.sources = tuple(sources)

    @cached_property
    def kits(self) -> dict[str, Kit]:
        """The kits by name, sorted; broken ones as well."""
        found: dict[str, Kit] = {}
        for source in self.sources:
            for kit in source.kits:
                found.setdefault(kit.name, kit)
        return dict(sorted(found.items()))

    @cached_property
    def prompts(self) -> dict[str, PromptFile]:
        """The prompts by name, sorted; broken ones as well."""
        found: dict[str, PromptFile] = {}
        for source in self.sources:
            for prompt in source.prompts:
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
    def _rules(self) -> Iterator[tuple[str, CatalogRules]]:
        for source in self.sources:
            yield from source.rules

    @cached_property
    def problems(self) -> tuple[tuple[Problem, ...], ...]:
        """
        What the files of the space have wrong in regard to each other, per
        source: names used twice, and rules about what the space doesn't have.
        """
        return tuple(tuple(self._problems(source)) for source in self.sources)

    def _problems(self, source: SourceCatalog) -> Iterator[Problem]:
        yield from self._twice(source)
        for path, rules in source.rules:
            unknown = [
                name
                for name in dict.fromkeys((*rules.mandatory, *rules.offer))
                if name not in self.kits
            ]
            if unknown:
                yield Problem(
                    code="unknown_kit",
                    message=f"the space has no kit {bounded_names(unknown)}",
                    subject=path,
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
                    subject=path,
                )
        yield from self._without_effect(source)

    def _twice(self, source: SourceCatalog) -> Iterator[Problem]:
        for kind, items, known in (
            ("kit", source.kits, self.kits),
            ("prompt", source.prompts, self.prompts),
        ):
            for item in items:
                if known[item.name] is not item:
                    yield Problem(
                        code=f"duplicate_{kind}",
                        message=f"another {kind} {item.name!r} of the space "
                        f"comes first, so this one is not used",
                        subject=item.path,
                    )

    def _without_effect(self, source: SourceCatalog) -> Iterator[Problem]:
        """Yield one problem for all undeclared domain tags of a source, and
        one for all keys nothing reads."""
        tags: dict[str, set[str]] = {}
        keys: dict[str, set[str]] = {}
        for kit in source.kits:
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
    its other kits and domains, its prompts, and its sources, whose further
    files can name any of these.
    """

    kits: Mapping[str, Kit]
    mandatory: frozenset[str]
    domains: Mapping[str, str]
    prompts: Mapping[str, PromptFile] = field(default_factory=dict, init=False)
    sources: tuple[SourceCatalog, ...] = field(default=(), init=False)


def _joined(values: dict[str, set[str]]) -> str:
    return ", ".join(sorted(set().union(*values.values())))


__all__ = [
    "AUTHOR_CASES_FILENAME",
    "CasesFile",
    "SharedCatalog",
    "SourceCatalog",
    "SpaceCatalog",
    "bounded_names",
]
