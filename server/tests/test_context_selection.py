"""
Tests for kit selection with a caller context (``app.retrieval``).

A context says what the project or team the task is for does. These tests
run over small synthetic catalogs with keyword-only retrieval and stub LLM
backends: no model download, no network.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app import retrieval_index
from app.rerank import _RERANK_CONTEXT, _RERANK_SYSTEM
from app.retrieval import select_hybrid


class _Backend:
    """A stub LLM backend that keeps the candidates and records prompts."""

    name = "stub"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def complete_json(self, *, system: str, user: str, timeout: float) -> dict:
        self.calls.append((system, user))
        return {"kits": []}


def _write_kit(
    base: Path, name: str, summary: str, domains: str = "[]"
) -> None:
    instr = base / name / "v1" / "instructions"
    instr.mkdir(parents=True)
    (instr / "invariant.md").write_text("## Invariants\n\nRules.\n")
    (instr / "index.toml").write_text(
        f'summary = "{summary}"\ndomains = {domains}\n\n'
        "[[sections]]\n"
        'file = "invariant.md"\ntitle = "Invariants"\n'
        'gloss = "Core rules"\nalways_load = true\n'
    )
    (base / name / "CHANGELOG.md").write_text("## v1\n\nInitial.\n")


@pytest.fixture()
def catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    public = tmp_path / "kits"
    _write_kit(public, "web-api", "Deploy a new HTTP API service.")
    _write_kit(public, "net-provisioning", "Deploy a new customer VPN service.")
    fake = SimpleNamespace(
        kits_root=public, private_kits_root=tmp_path / "private"
    )
    monkeypatch.setattr("app.kits.get_settings", lambda: fake)
    monkeypatch.setattr("app.private_kits.get_settings", lambda: fake)
    retrieval_index.clear_caches()
    return public


_TASK_HEAD = "Task:\ndeploy a new service\n\n"


@pytest.mark.parametrize(
    ("context", "system", "head"),
    [
        (
            "The ISP network team.",
            _RERANK_SYSTEM + _RERANK_CONTEXT,
            _TASK_HEAD + "Context:\nThe ISP network team.\n\n",
        ),
        ("  ", _RERANK_SYSTEM, _TASK_HEAD),
        (None, _RERANK_SYSTEM, _TASK_HEAD),
    ],
    ids=["context", "blank", "none"],
)
def test_rerank_prompt_carries_the_context(
    catalog: Path, context: str | None, system: str, head: str
) -> None:
    """Ensure the rerank sees the caller's context, and without one gets the
    prompt it got before contexts existed."""
    backend = _Backend()
    select_hybrid(
        "deploy a new service", subject=None, backend=backend, context=context
    )
    ((sent_system, sent_user),) = backend.calls
    assert sent_system == system
    assert sent_user.startswith(head + "Candidate kits:\n1. ")


# --- domains ------------------------------------------------------------------

_NET_TEAM = "We run the routers of an internet provider and sell VPNs."


@pytest.fixture()
def domain_catalog(catalog: Path) -> Path:
    """The two deploy kits, tagged with their domains, plus untagged kits."""
    for kit, domain in (
        ("web-api", "software-development"),
        ("net-provisioning", "network-operations"),
    ):
        index = catalog / kit / "v1" / "instructions" / "index.toml"
        index.write_text(
            index.read_text().replace("domains = []", f'domains = ["{domain}"]')
        )
    _write_kit(catalog, "service-docs", "Document a new service.")
    _write_kit(catalog, "release-notes", "Write release notes.")
    (catalog / "domains.toml").write_text(
        "[domains.network-operations]\n"
        'description = "Routers, customer VPNs and internet access."\n\n'
        "[domains.software-development]\n"
        'description = "Web APIs, backend services and front ends."\n'
    )
    retrieval_index.clear_caches()
    return catalog


@pytest.mark.parametrize(
    ("context", "listed"),
    [
        (
            _NET_TEAM,
            {
                "net-provisioning [network-operations]",
                "web-api [software-development]",
                "service-docs",
            },
        ),
        (None, {"net-provisioning", "web-api", "service-docs"}),
    ],
    ids=["context", "none"],
)
def test_rerank_lists_domain_tags_with_a_context(
    domain_catalog: Path, context: str | None, listed: set[str]
) -> None:
    """
    Ensure the rerank sees each candidate's domain tags when a context
    is given, and the listing it saw before contexts existed otherwise.
    """
    backend = _Backend()
    select_hybrid(
        "deploy a new service", subject=None, backend=backend, context=context
    )
    ((_, user),) = backend.calls
    lines = user.split("Candidate kits:\n", 1)[1].splitlines()
    labels = {line.split(". ", 1)[1].split(": ", 1)[0] for line in lines}
    assert labels == listed
