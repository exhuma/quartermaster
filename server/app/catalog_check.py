"""
Check a kit catalog the way Quartermaster loads and selects from it.

Meant for catalog authors and their CI, with no Quartermaster environment
(no IdP, no embeddings model, no network)::

    uv run python -m app.catalog_check --kits-root ./kits
    uv run python -m app.catalog_check --kits-root ./kits --json --strict
    uv run python -m app.catalog_check --kits-root ./design --team design

Errors (exit status 1) are kit majors the server cannot load or cannot serve
as a skill, a malformed ``catalog.toml``, ``offer`` entries for kits the
layer does not hold and domain tags no ``catalog.toml`` declares (the server
ignores them). Warnings are things worth fixing:
``mandatory`` names no kit of the checked catalog holds (another layer may),
manifest keys with no effect (``always_select`` among them: use
``mandatory``), ``requires_tools`` unknown to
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
import logging
import os
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app import domains as domains_mod
from app import kits as kits_mod
from app import private_kits
from app.catalog_rules import (
    CATALOG_FILENAME,
    read_rules,
    validate_team_id,
)
from app.config import KitLayerConfig, load_known_tools
from app.eval.corpus import derive_self_probes
from app.kit_files import ignored_files
from app.retrieval import retrieve
from app.retrieval_documents import build_documents
from app.retrieval_index import tokenize
from app.skills.catalog import SKILL_ERRORS, render_kit_skill
from app.skills.generate import (
    DESCRIPTION_LIMIT,
    is_major_version,
    is_skill_name,
)
from app.visibility import Caller

#: A self-probe must retrieve its kit within this many kits.
PROBE_RANK = 3
#: Descriptions with this Jaccard keyword overlap are near-duplicates.
DUPLICATE_JACCARD = 0.6
#: Descriptions shorter than this (characters) say too little to select by.
MIN_DESCRIPTION = 20

#: The role of the checked team's layer, and the viewer that holds it: the
#: check sees everything the checked layer has.
_CHECKED_ROLE = "checked"
_VIEWER = Caller(None, frozenset({_CHECKED_ROLE}))

ERROR = "error"
WARNING = "warning"


@dataclass(frozen=True)
class Finding:
    """One problem: severity, kit (and major), a stable code, the message."""

    severity: str
    kit: str
    version: str | None
    code: str
    message: str


def _load_problems(name: str, version: str, error: str | None) -> list[Finding]:
    """Return the errors for a major that does not load or cannot be served."""
    if error is not None:
        return [Finding(ERROR, name, version, "load", error)]
    if not is_skill_name(name) or not is_major_version(version):
        return [
            Finding(
                ERROR,
                name,
                version,
                "skill",
                "not served as a skill: invalid name (1-64 lowercase "
                "letters, digits and single hyphens)",
            )
        ]
    try:
        render_kit_skill(name, version, _VIEWER)
    except SKILL_ERRORS as exc:
        return [
            Finding(
                ERROR, name, version, "skill", f"not served as a skill: {exc}"
            )
        ]
    return []


def _file_warnings(name: str, version: str) -> list[Finding]:
    kit = kits_mod.find_kit(name, _VIEWER)
    return [
        Finding(
            WARNING,
            name,
            version,
            "file-ignored",
            f"{file!r} is not served: use a plain file directly in the "
            "folder, with a simple name, and put Markdown in a section",
        )
        for file in ignored_files(kit.versions[version].parents[1])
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


def _manifest_findings(
    name: str, known_tools: frozenset[str] | None
) -> list[Finding]:
    try:
        kit = kits_mod.find_kit(name, _VIEWER)
        manifest = kits_mod._load_manifest(kit.layer.path, kit.name)
    except (ValueError, OSError, kits_mod.KitNotFoundError) as exc:
        return [Finding(ERROR, name, None, "manifest", str(exc))]
    out = []
    if manifest.ignored_keys:
        keys = ", ".join(manifest.ignored_keys)
        out.append(
            Finding(
                WARNING,
                name,
                None,
                "manifest-keys",
                f"applicability.json keys have no effect, remove them: {keys}"
                + (
                    "; 'always_select' is replaced by 'mandatory' in "
                    f"{CATALOG_FILENAME}"
                    if "always_select" in manifest.ignored_keys
                    else ""
                ),
            )
        )
    unknown = [
        t
        for t in manifest.requires_tools
        if known_tools is not None and t not in known_tools
    ]
    if unknown:
        out.append(
            Finding(
                WARNING,
                name,
                None,
                "unknown-tools",
                f"requires_tools names tools not in the known-tools file: "
                f"{', '.join(unknown)}",
            )
        )
    return out


def _domain_findings(
    name: str, version: str, tags: list[str], declared: set[str]
) -> list[Finding]:
    """Return the error for a major's tags no ``catalog.toml`` declares."""
    unknown = [tag for tag in tags if tag not in declared]
    if not unknown:
        return []
    return [
        Finding(
            ERROR,
            name,
            version,
            "unknown-domain",
            f"names domains no {CATALOG_FILENAME} declares, "
            f"ignored by the server: {', '.join(unknown)}",
        )
    ]


def _rules_findings(known_kits: set[str]) -> list[Finding]:
    """Return the findings about the ``catalog.toml`` of every layer."""
    out: list[Finding] = []
    for layer in kits_mod.visible_catalog(_VIEWER).layers:
        where = f"layer {layer.name!r}"
        rules, problems = read_rules(
            layer.path, layer=layer.name, company_wide=layer.company_wide
        )
        out += [Finding(ERROR, "*", None, "catalog", p) for p in problems]
        own = set(kits_mod._kit_version_paths(layer.path))
        out += [
            Finding(
                ERROR,
                kit,
                None,
                "offer-unknown-kit",
                f"{CATALOG_FILENAME} of {where} offers a kit it does not "
                f"hold: only a layer's own kits can be offered",
            )
            for kit in sorted(set(rules.offer) - own)
        ]
        out += [
            Finding(
                WARNING,
                address,
                None,
                "mandatory-unknown",
                f"{CATALOG_FILENAME} of {where} makes {address!r} mandatory "
                f"but no kit of this catalog has that name (it may be a "
                f"company-wide kit of another layer)",
            )
            for address in rules.mandatory
            if "/" not in address and address not in known_kits
        ]
    return out


def _quality_findings(severity: str) -> list[Finding]:
    """Return the self-probe and near-duplicate findings."""
    docs, _warnings = build_documents(_VIEWER)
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
    *, known_tools: frozenset[str] | None = None, strict: bool = False
) -> dict[str, Any]:
    """
    Check the catalog the kit read path currently points at.

    :param known_tools: Tool IDs the deployment knows (``None`` = no check).
    :param strict: Report the quality findings as errors.
    :returns: ``{kits, majors, errors, warnings}``; the last two are lists of
        :class:`Finding` as dicts.
    """
    infos = kits_mod.list_all_kits(_VIEWER)
    registry, _problems = domains_mod.load_registry(_VIEWER)
    findings = _rules_findings({info.name for info in infos})
    majors = 0
    for info in infos:
        findings += _manifest_findings(info.name, known_tools)
        for version in info.versions:
            majors += 1
            try:
                outline = kits_mod.read_kit_outline(
                    info.name, version, subject=_VIEWER
                )
                error = None
            except (*SKILL_ERRORS, kits_mod.CatalogValidationError) as exc:
                outline, error = {"summary": "", "domains": []}, str(exc)
            problems = _load_problems(info.name, version, error)
            findings += problems
            if not problems:
                findings += _file_warnings(info.name, version)
                findings += _description_warnings(
                    info.name, version, str(outline["summary"])
                )
                findings += _domain_findings(
                    info.name, version, outline["domains"], set(registry)
                )
    if not infos:
        findings.append(Finding(ERROR, "*", None, "empty", "no kits found"))
    findings += _quality_findings(ERROR if strict else WARNING)
    return {
        "kits": len(infos),
        "majors": majors,
        "errors": [asdict(f) for f in findings if f.severity == ERROR],
        "warnings": [asdict(f) for f in findings if f.severity == WARNING],
    }


def _label(f: dict[str, Any]) -> str:
    return f"{f['kit']} {f['version']}" if f["version"] else str(f["kit"])


def format_text(report: dict[str, Any]) -> str:
    """Render the report as plain text, one line per finding."""
    lines = [f"{report['kits']} kits, {report['majors']} majors"]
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
    parser.add_argument(
        "--team",
        metavar="ID",
        help="check the catalog as the one of team ID (a kit layer with a "
        "role) instead of a company-wide one: only then may it offer kits",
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
    try:
        if args.team:
            validate_team_id(args.team, "--team")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    tools_file = os.environ.get("QM_KNOWN_TOOLS_FILE")
    try:
        known = load_known_tools(Path(tools_file)) if tools_file else None
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    # The findings carry the loader's messages; its log lines would repeat them.
    logging.getLogger("app").setLevel(logging.ERROR)
    # Point the kit read path at the catalog without a full Settings.
    layer = KitLayerConfig(
        name=args.team or "default",
        path=args.kits_root,
        role=_CHECKED_ROLE if args.team else None,
    )
    settings = SimpleNamespace(
        effective_layers=[layer],
        kits_root=args.kits_root,
        private_kits_root=args.kits_root / ".no-private-kits",
    )
    kits_mod.get_settings = lambda: settings  # type: ignore[assignment]
    private_kits.get_settings = lambda: settings  # type: ignore[assignment]
    report = check_catalog(known_tools=known, strict=args.strict)
    print(json.dumps(report, indent=2) if args.json else format_text(report))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
