"""
Check a kit catalog the way Quartermaster loads and selects from it.

Meant for catalog authors and their CI, with no Quartermaster environment
(no IdP, no embeddings model, no network)::

    uv run python -m app.catalog_check --kits-root ./kits
    uv run python -m app.catalog_check --kits-root ./kits --json --strict

The report names the kits that the folder offers to other spaces.
Errors (exit status 1) are the problems the web UI would show at a source with
these files (:mod:`app.source_catalog`), such as a kit major that cannot be
loaded, two kits of one name, a malformed ``catalog.toml`` or one that names
kits or domains the folder does not have, and kit majors that cannot be served
as a skill. Warnings are things worth fixing: manifest keys with no effect,
``requires_tools`` unknown to
``QM_KNOWN_TOOLS_FILE`` (the only setting read), descriptions that are very
short or cut at 1024 characters. The
quality gate adds two warnings, errors with ``--strict``:

* **self-probe**: the task derived from a major's description
  (:func:`app.eval.corpus.self_probe_text`) must retrieve its kit in the top
  :data:`PROBE_RANK`. Retrieval here is BM25 alone; the server also uses
  embeddings, so this is the stricter bar.
* **near-duplicate**: two kits whose descriptions share at least
  :data:`DUPLICATE_JACCARD` of their keywords (Jaccard similarity of the
  BM25 tokens) compete for the same tasks.
"""

import argparse
import json
import os
import sys
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.config import load_known_tools
from app.eval.corpus import derive_self_probes
from app.folder_files import folder_files
from app.kit_files import FILE_DIRS
from app.kit_index import Kit
from app.retrieval import retrieve
from app.retrieval_documents import build_documents
from app.retrieval_index import tokenize
from app.skills.catalog import render_kit_skill
from app.skills.generate import DESCRIPTION_LIMIT, is_skill_name
from app.source_catalog import SourceCatalog, SpaceCatalog
from app.visibility import VisibleCatalog

#: A self-probe must retrieve its kit within this many kits.
PROBE_RANK = 3
#: Descriptions with this Jaccard keyword overlap are near-duplicates.
DUPLICATE_JACCARD = 0.6
#: Descriptions shorter than this (characters) say too little to select by.
MIN_DESCRIPTION = 20

ERROR = "error"
WARNING = "warning"

#: Problems that leave everything served as it was meant.
_HARMLESS = {"ignored_keys"}


@dataclass(frozen=True)
class Finding:
    """One problem: severity, kit (and major) or file, a stable code, the
    message."""

    severity: str
    kit: str
    version: str | None
    code: str
    message: str


def _problem_findings(content: SpaceCatalog) -> list[Finding]:
    """Return what the web UI would show at the source."""
    problems = [
        *(p for source in content.sources for p in source.problems),
        *(p for found in content.problems for p in found),
    ]
    return [
        Finding(
            WARNING if p.code in _HARMLESS else ERROR,
            p.subject or "*",
            None,
            p.code.replace("_", "-"),
            p.message,
        )
        for p in problems
    ]


def _skill_errors(kit: Kit, version: str) -> list[Finding]:
    """Return the error for a major that cannot be served as a skill."""
    error: object = None
    if not is_skill_name(kit.name):
        error = "the name is longer than 64 characters"
    else:
        try:
            render_kit_skill(kit, version)
        except (ValueError, OSError) as exc:
            error = exc
    if error is None:
        return []
    message = f"not served as a skill: {error}"
    return [Finding(ERROR, kit.name, version, "skill", message)]


def _ignored_files(root: Path, kit: Kit, version: str) -> Iterator[str]:
    """
    Yield what lies in the file folders of a major but is not served.

    Hidden files and ``__pycache__``, which tools leave behind, are left out.
    """
    served = kit.majors[version].files
    for directory in FILE_DIRS:
        folder = root / kit.path / version / directory
        if folder.is_dir() and not folder.is_symlink():
            for name in sorted(entry.name for entry in folder.iterdir()):
                path = f"{directory}/{name}"
                hidden = name.startswith((".", "__pycache__"))
                if path not in served and not hidden:
                    yield path


def _file_warnings(root: Path, kit: Kit, version: str) -> list[Finding]:
    return [
        Finding(
            WARNING,
            kit.name,
            version,
            "file-ignored",
            f"{file!r} is not served: use a plain file directly in the "
            "folder, with a simple name, and put Markdown in a section",
        )
        for file in _ignored_files(root, kit, version)
    ]


def _description_warnings(
    name: str, version: str, summary: str
) -> list[Finding]:
    text = summary.strip()
    if len(text) < MIN_DESCRIPTION:
        return [
            Finding(
                WARNING,
                name,
                version,
                "description-short",
                f"description has {len(text)} characters; selection works "
                f"on what it says (at least {MIN_DESCRIPTION})",
            )
        ]
    if len(text) > DESCRIPTION_LIMIT:
        return [
            Finding(
                WARNING,
                name,
                version,
                "description-truncated",
                f"description has {len(text)} characters; the skill "
                f"description is cut at {DESCRIPTION_LIMIT}",
            )
        ]
    return []


def _tool_warnings(
    kit: Kit, known_tools: frozenset[str] | None
) -> list[Finding]:
    unknown = [
        t
        for t in kit.manifest.requires_tools
        if known_tools is not None and t not in known_tools
    ]
    if not unknown:
        return []
    return [
        Finding(
            WARNING,
            kit.name,
            None,
            "unknown-tools",
            f"requires_tools names tools not in the known-tools file: "
            f"{', '.join(unknown)}",
        )
    ]


def _quality_findings(catalog: VisibleCatalog, severity: str) -> list[Finding]:
    """Return the self-probe and near-duplicate findings."""
    docs, _warnings = build_documents(catalog)
    out = []
    majors = [(d.name, d.version, d.summary) for d in docs]
    for case in derive_self_probes(majors):
        kit = case.kits_include[0]
        version = case.id.rsplit("@", 1)[1]
        top = [h.doc.name for h in retrieve(case.task, docs, top_n=PROBE_RANK)]
        if kit not in top:
            out.append(
                Finding(
                    severity,
                    kit,
                    version,
                    "self-probe",
                    f"its own description does not retrieve it in the top "
                    f"{PROBE_RANK} (got: {', '.join(top) or 'nothing'})",
                )
            )
    tokens = [set(t) for t in tokenize([d.summary for d in docs])]
    for i, a in enumerate(docs):
        for j in range(i + 1, len(docs)):
            b = docs[j]
            union = tokens[i] | tokens[j]
            jaccard = len(tokens[i] & tokens[j]) / len(union) if union else 0.0
            if a.name != b.name and jaccard >= DUPLICATE_JACCARD:
                out.append(
                    Finding(
                        severity,
                        a.name,
                        a.version,
                        "near-duplicate",
                        f"description overlaps {b.name} {b.version} "
                        f"({jaccard:.2f} Jaccard, limit "
                        f"{DUPLICATE_JACCARD}); tasks cannot tell them apart",
                    )
                )
    return out


def check_catalog(
    root: Path,
    *,
    known_tools: frozenset[str] | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    """
    Check the catalog in a folder.

    :param root: The folder.
    :param known_tools: Tool IDs the deployment knows (``None`` = no check).
    :param strict: Report the quality findings as errors.
    :returns: ``{kits, majors, offered, errors, warnings}``; *offered* names
        the kits that other spaces may subscribe to, the last two are lists of
        :class:`Finding` as dicts.
    """
    content = SpaceCatalog([SourceCatalog(folder_files(root))])
    catalog = VisibleCatalog({"": content})
    findings = _problem_findings(content)
    for kit in (visible.kit for visible in catalog.kits):
        if kit.error() is None:
            findings += _tool_warnings(kit, known_tools)
        for version in kit.majors:
            if kit.error(version) is not None:
                continue
            findings += _skill_errors(kit, version)
            findings += _file_warnings(root, kit, version)
            findings += _description_warnings(
                kit.name, version, kit.index(version).summary
            )
    findings += _quality_findings(catalog, ERROR if strict else WARNING)
    return {
        "kits": len(catalog.kits),
        "majors": sum(len(visible.kit.majors) for visible in catalog.kits),
        "offered": [*content.offered],
        "errors": [asdict(f) for f in findings if f.severity == ERROR],
        "warnings": [asdict(f) for f in findings if f.severity == WARNING],
    }


def _label(f: dict[str, Any]) -> str:
    return f"{f['kit']} {f['version']}" if f["version"] else str(f["kit"])


def format_text(report: dict[str, Any]) -> str:
    """Render the report as plain text, one line per finding."""
    lines = [f"{report['kits']} kits, {report['majors']} majors"]
    if report["offered"]:
        lines.append(f"Offered to other spaces: {', '.join(report['offered'])}")
    for title in ("errors", "warnings"):
        lines.append(f"{title.capitalize()}: {len(report[title])}")
        lines += [
            f"  {_label(f)}: [{f['code']}] {f['message']}"
            for f in report[title]
        ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """
    Run the catalog check.

    :param argv: Command-line arguments (defaults to ``sys.argv[1:]``).
    :returns: ``1`` when there are errors, else ``0``.
    """
    parser = argparse.ArgumentParser(
        prog="python -m app.catalog_check",
        description="Check a Quartermaster kit catalog.",
    )
    parser.add_argument(
        "--kits-root", type=Path, required=True, help="the kit catalog"
    )
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="report self-probe and near-duplicate findings as errors",
    )
    args = parser.parse_args(argv)
    if not args.kits_root.is_dir():
        print(f"error: {args.kits_root} is not a directory", file=sys.stderr)
        return 1
    tools_file = os.environ.get("QM_KNOWN_TOOLS_FILE")
    try:
        known = load_known_tools(Path(tools_file)) if tools_file else None
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    report = check_catalog(
        args.kits_root, known_tools=known, strict=args.strict
    )
    print(json.dumps(report, indent=2) if args.json else format_text(report))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
