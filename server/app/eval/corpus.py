"""Evaluation corpus for kit selection — domain-agnostic.

The active kit root *is* the catalog, so the corpus adapts to whatever kits an
instance serves (software, baking, legal — anything). Two sources:

* **catalog-derived** — one self-probe per kit major, a task written from the
  major's summary, which should select that kit. Comprehensive per-kit
  coverage with no hand-labeling.
* **authored** — an OPTIONAL ``eval-cases.yaml`` at the kit-catalog root,
  written by whoever owns the domain: natural-language tasks with the kits
  they should (``kits_include``) and must not (``kits_forbid``) select, in
  that domain's own vocabulary. Nothing domain-specific ships with the
  server; the author supplies it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

# The literal placeholder kit shipped in some catalogs; it describes nothing.
_SKIP_KITS = {"test"}

# Conventional author-supplied cases file, discovered at the kit-catalog root.
# Kit discovery only scans directories, so a plain file here never clashes
# with a kit.
AUTHOR_CASES_FILENAME = "eval-cases.yaml"

CASE_SETS = ("catalog", "authored", "all")


@dataclass(frozen=True)
class Case:
    """
    One probe: a task plus the kits it should and must not select.

    :param id: Unique case id, prefixed with its source.
    :param task: The task text.
    :param source: ``self-probe``, ``authored`` or a file's own subset tag.
    :param kits_include: Kits the task should select.
    :param kits_forbid: Kits the task must not select.
    :param context: What the project or team does, passed to the selection
        with the task; ``None`` for a task without context.
    """

    id: str
    task: str
    source: str
    kits_include: list[str] = field(default_factory=list)
    kits_forbid: list[str] = field(default_factory=list)
    context: str | None = None

    def to_meta(self) -> dict[str, Any]:
        """Return the case as plain data for a report."""
        return {
            "id": self.id,
            "task": self.task,
            "context": self.context,
            "source": self.source,
            "expect": {
                "kits_include": self.kits_include,
                "kits_forbid": self.kits_forbid,
            },
        }


def _normalize_authored(
    raw: dict[str, Any], index: int, source: str = "authored"
) -> Case:
    cid = str(raw.get("id") or f"case-{index}")
    task = raw.get("task")
    if not task:
        raise ValueError(f"authored case {cid!r} has no 'task'")
    expect = raw.get("expect") or {}
    return Case(
        id=f"{source}::{cid}",
        task=str(task),
        source=source,
        kits_include=list(
            raw.get("kits_include") or expect.get("kits_include") or []
        ),
        kits_forbid=list(
            raw.get("kits_forbid") or expect.get("kits_forbid") or []
        ),
        context=str(raw.get("context") or "").strip() or None,
    )


def load_author_cases(kits_root: Path | str | None) -> list[Case]:
    """Load the optional author-supplied ``eval-cases.yaml`` from the root.

    Returns ``[]`` when the root is unset or the file is absent — authored
    cases are optional.
    """
    if not kits_root:
        return []
    path = Path(kits_root) / AUTHOR_CASES_FILENAME
    if not path.exists():
        return []
    return load_cases_file(path)


def load_cases_file(path: Path | str, source: str = "authored") -> list[Case]:
    """Load cases in the ``eval-cases.yaml`` format from *path*.

    A case may set ``source`` to tag its subset (e.g. ``negative``); it
    defaults to *source*. A case with ``kits_include: []`` expects no kit.
    A case may set ``context``: what the project or team does, passed to
    the selection with the task.
    """
    doc = yaml.safe_load(Path(path).read_text()) or {}
    raw_cases = doc.get("cases") or []
    return [
        _normalize_authored(rc, i, str(rc.get("source") or source))
        for i, rc in enumerate(raw_cases)
    ]


# Leading boilerplate that carries no meaning in a probe ("Rules for X").
_PROBE_PREFIX_RE = re.compile(
    r"^(rules for|how to|conventions for|using)\s+", re.IGNORECASE
)
# A first clause ends at a sentence end, colon, semicolon, dash or "with".
_CLAUSE_END_RE = re.compile(r"[.:;]\s|\s[—–-]\s|[.:;]$")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def self_probe_text(summary: str) -> str:
    """Turn a kit summary into a probe that is not the summary verbatim.

    Method (deterministic): drop Markdown link targets and backticks, keep
    the first clause (up to the first ``.``/``:``/``;``/dash), strip a
    leading boilerplate phrase ("Rules for", "How to", ...) and wrap the
    rest in a fixed agent-task template.
    """
    text = _MD_LINK_RE.sub(r"\1", summary).replace("`", "").strip()
    match = _CLAUSE_END_RE.search(text)
    clause = text[: match.start()] if match else text
    clause = _PROBE_PREFIX_RE.sub("", clause.strip()).strip()
    return f"I need help with {clause} in this project."


def derive_self_probes(majors: list[tuple[str, str, str]]) -> list[Case]:
    """One probe per kit major, from its summary, expecting that kit.

    :param majors: ``(kit, version, summary)`` triples, one per major.
    :returns: Cases with source ``self-probe``; majors whose probe text
        repeats an earlier one (same summary) are dropped.
    """
    seen: set[str] = set()
    cases: list[Case] = []
    for name, version, summary in majors:
        if name in _SKIP_KITS or not summary.strip():
            continue
        task = self_probe_text(summary)
        if task in seen:
            continue
        seen.add(task)
        cases.append(
            Case(
                id=f"self-probe::{name}@{version}",
                task=task,
                source="self-probe",
                kits_include=[name],
            )
        )
    return cases


def build_cases(
    which: str,
    majors: list[tuple[str, str, str]],
    kits_root: Path | str | None,
) -> list[Case]:
    """Assemble the requested set (``catalog`` | ``authored`` | ``all``).

    :param which: The case set.
    :param majors: ``(kit, version, summary)`` per kit major, for the
        self-probes of the ``catalog`` set.
    :param kits_root: The catalog root holding the optional
        ``eval-cases.yaml``.
    """
    if which not in CASE_SETS:
        raise ValueError(
            f"unknown case set {which!r}; expected one of {CASE_SETS}"
        )
    cases: list[Case] = []
    if which in ("authored", "all"):
        cases.extend(load_author_cases(kits_root))
    if which in ("catalog", "all"):
        cases.extend(derive_self_probes(majors))
    return cases
