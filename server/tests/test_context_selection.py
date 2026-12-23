"""
Tests for kit selection with a caller context (``app.retrieval``).

A context says what the project or team the task is for does. These tests
run over small synthetic catalogs with keyword-only retrieval (so domains
match by keywords) unless they name a stub embedder, and with stub LLM
backends: no model download, no network.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import retrieval_index
from app.rerank import _RERANK_CONTEXT, _RERANK_SYSTEM
from app.retrieval import CallerScope, DomainBoost, retrieve, select_hybrid
from app.retrieval_documents import build_documents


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
        "deploy a new service",
        subject=None,
        backend=backend,
        scope=CallerScope(context),
    )
    ((sent_system, sent_user),) = backend.calls
    assert sent_system == system
    assert sent_user.startswith(head + "Candidate kits:\n1. ")


# --- domains ------------------------------------------------------------------

_NET_TEAM = "We run the routers of an internet provider and sell VPNs."
_APP_TEAM = "We build web APIs and the backend of an online shop."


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
    (catalog / "catalog.toml").write_text(
        "[domains.network-operations]\n"
        'description = "Routers, customer VPNs and internet access."\n\n'
        "[domains.software-development]\n"
        'description = "Web APIs, backend services and front ends."\n'
    )
    retrieval_index.clear_caches()
    return catalog


def _settings(tmp_path: Path, weight: float) -> SimpleNamespace:
    return SimpleNamespace(
        embeddings_cache_dir=tmp_path / "cache",
        domain_min_score=0.58,
        domain_max_gap=0.05,
        domain_boost_weight=weight,
    )


def _select(
    tmp_path: Path,
    context: str | None,
    weight: float = 0.05,
    pins: dict[str, str] | None = None,
):
    _, selection = select_hybrid(
        "deploy a new service",
        subject=None,
        settings=_settings(tmp_path, weight),
        backend=None,
        scope=CallerScope(context, pins or {}),
    )
    return selection


@pytest.mark.parametrize(
    ("context", "first", "domain"),
    [
        (_NET_TEAM, "net-provisioning", "network-operations"),
        (_APP_TEAM, "web-api", "software-development"),
    ],
    ids=["network-team", "app-team"],
)
def test_context_puts_its_domain_kit_first(
    domain_catalog: Path, tmp_path: Path, context: str, first: str, domain: str
) -> None:
    """
    Ensure the same task selects the kit made for the caller's domain
    first, says why (an untagged kit fits any domain), and reports the
    matched domain.
    """
    selection = _select(tmp_path, context)

    reasons = {c["name"]: c["reasons"] for c in selection["candidates"]}
    assert selection["candidates"][0]["name"] == first
    assert f"domain:{domain}" in reasons[first]
    assert "domain:*" in reasons["service-docs"]
    assert [d["id"] for d in selection["domains"]] == [domain]


@pytest.mark.parametrize(
    ("pins", "boosted_by"),
    [(None, []), ({"gateway": "v1"}, ["domain:network-operations"])],
    ids=["unpinned-v2", "pinned-v1"],
)
def test_kit_fits_the_domains_of_the_major_it_is_served_at(
    domain_catalog: Path,
    tmp_path: Path,
    pins: dict[str, str] | None,
    boosted_by: list[str],
) -> None:
    """
    Ensure a kit whose majors are made for different domains is boosted by
    the domains of the major the caller is served at, even when another
    major matches the task better.
    """
    _write_kit(
        domain_catalog,
        "gateway",
        "Deploy a new gateway service.",
        '["network-operations"]',
    )
    v2 = domain_catalog / "gateway" / "v2" / "instructions"
    shutil.copytree(v2.parent.parent / "v1" / "instructions", v2)
    (v2 / "index.toml").write_text(
        'summary = "Operate the gateway."\n'
        'domains = ["software-development"]\n\n'
        "[[sections]]\n"
        'file = "invariant.md"\ntitle = "Invariants"\n'
        'gloss = "Core rules"\nalways_load = true\n'
    )
    retrieval_index.clear_caches()

    selection = _select(tmp_path, _NET_TEAM, pins=pins)

    reasons = {c["name"]: c["reasons"] for c in selection["candidates"]}
    domain_reasons = [r for r in reasons["gateway"] if r.startswith("domain:")]
    assert domain_reasons == boosted_by


@pytest.mark.parametrize(
    "context", [None, "We bake bread."], ids=["no-context", "no-match"]
)
def test_selection_is_unchanged_without_a_matched_domain(
    domain_catalog: Path, tmp_path: Path, context: str | None
) -> None:
    """
    Ensure a call without context, or whose context matches no domain,
    selects exactly as with no boost.
    """
    selection = _select(tmp_path, context)
    assert selection == _select(tmp_path, None, weight=0.0)
    assert selection["domains"] == []


def test_selection_is_unchanged_without_domains(
    catalog: Path, tmp_path: Path
) -> None:
    """Ensure a context changes nothing in a catalog without domains."""
    assert _select(tmp_path, _NET_TEAM) == _select(tmp_path, None)


_SOFTWARE_BOOST = DomainBoost({"software-development": 1.0}, 0.05)


def test_boost_reorders_without_dropping_or_lowering_kits(
    domain_catalog: Path,
) -> None:
    """
    Ensure the boost adds only to the kits that fit the context (tagged
    with a matched domain, or untagged), before the candidate cut: every
    kit stays, a kit made for another domain keeps its score, the boosted
    kits keep their order, and the boosted runner-up makes a one-kit cut.
    """
    docs, _ = build_documents(None)
    task, boost = "deploy a new service", _SOFTWARE_BOOST
    plain = {h.doc.name: h for h in retrieve(task, docs)}
    boosted = {h.doc.name: h for h in retrieve(task, docs, boost=boost)}
    (top,) = retrieve(task, docs, top_n=1, boost=boost)

    assert list(plain)[:2] == ["net-provisioning", "web-api"]
    assert boosted.keys() == plain.keys()
    raised = {n for n in plain if boosted[n].score > plain[n].score}
    kept = {n for n in plain if boosted[n].score == plain[n].score}
    assert (raised, kept) == ({"web-api", "service-docs"}, {"net-provisioning"})
    # The list keeps the fused order: rank d gains weight / (60 + d).
    gains = {n: boosted[n].score - plain[n].score for n in raised}
    assert gains == pytest.approx(
        {"web-api": 0.05 / 61, "service-docs": 0.05 / 62}
    )
    assert boosted["web-api"].domains == ("software-development",)
    assert boosted["service-docs"].domains == ("*",)
    assert top.doc.name == "web-api"


class _AxisEmbedder:
    """A stub embedder: one axis per domain word, so cosines are exact."""

    model_id = "axis-stub"
    _axes = ("routers", "backend")

    def encode(self, texts: list[str]) -> list[list[float]]:
        return [
            [float(word in text.lower()) for word in self._axes] + [0.5]
            for text in texts
        ]


def test_boost_weighs_the_same_with_and_without_embeddings(
    domain_catalog: Path, tmp_path: Path
) -> None:
    """
    Ensure the domain list weighs against the task's rankings together:
    two with embeddings, one without, so its push doubles with them.
    """
    docs, _ = build_documents(None)

    def gain(**runtime: object) -> float:
        """The push of the domain list's first kit."""
        task = "deploy a new service"
        plain = {h.doc.name: h for h in retrieve(task, docs, **runtime)}
        boosted = retrieve(task, docs, boost=_SOFTWARE_BOOST, **runtime)
        return max(h.score - plain[h.doc.name].score for h in boosted)

    with_embeddings = gain(embedder=_AxisEmbedder(), cache_dir=tmp_path)
    assert with_embeddings == pytest.approx(2 * gain())


@pytest.mark.parametrize(
    ("min_score", "max_gap", "expected"),
    [
        (0.5, 0.9, ["network-operations"]),
        (0.1, 0.9, ["network-operations", "software-development"]),
    ],
    ids=["floor", "gap"],
)
def test_selection_matches_domains_by_the_settings(
    domain_catalog: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    min_score: float,
    max_gap: float,
    expected: list[str],
) -> None:
    """
    Ensure selection with embeddings matches the context's domains by the
    configured floor and gap (the context scores 1.0 for one domain, 0.2
    for the other).
    """
    monkeypatch.setattr("app.embeddings.is_ready", lambda: True)
    monkeypatch.setattr(
        "app.embeddings.get_embedder", lambda _settings: _AxisEmbedder()
    )
    settings = SimpleNamespace(
        embeddings_cache_dir=tmp_path / "cache",
        domain_min_score=min_score,
        domain_max_gap=max_gap,
        domain_boost_weight=0.05,
    )
    engine, selection = select_hybrid(
        "deploy a new service",
        subject=None,
        settings=settings,
        backend=None,
        scope=CallerScope("Routers of an ISP."),
    )
    assert engine == "hybrid"
    assert [d["id"] for d in selection["domains"]] == expected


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
        "deploy a new service",
        subject=None,
        backend=backend,
        scope=CallerScope(context),
    )
    ((_, user),) = backend.calls
    lines = user.split("Candidate kits:\n", 1)[1].splitlines()
    labels = {line.split(". ", 1)[1].split(": ", 1)[0] for line in lines}
    assert labels == listed
