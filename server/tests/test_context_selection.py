"""
Tests for kit selection with a caller context (``app.retrieval``).

A context says what the work is about; kits made for other domains leave the
candidates (``app.context_filter``). These tests run over small synthetic
catalogs with stub embedders and LLM backends: no model download, no network.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import resolver, retrieval_index
from app.context_filter import ContextFilter, LeftOut
from app.domain_matching import DomainMatch
from app.rerank import _RERANK_CONTEXT, _RERANK_SYSTEM
from app.retrieval import CallerScope, select_hybrid
from tests.word_embedder import WordEmbedder, match_settings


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

_NET_TEAM = "We run the routers of an internet provider."
_APP_TEAM = "We build a web API for an online shop."
_HOUSEHOLD = "Planning dinners for a private household."


@pytest.fixture()
def domain_catalog(
    catalog: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """
    The two deploy kits, tagged with their domains, and one for both; a
    mandatory software kit; an untagged one; one with an undeclared tag only.
    """
    for kit, domain in (
        ("web-api", "software-development"),
        ("net-provisioning", "network-operations"),
    ):
        index = catalog / kit / "v1" / "instructions" / "index.toml"
        index.write_text(
            index.read_text().replace("domains = []", f'domains = ["{domain}"]')
        )
    both = '["software-development", "network-operations"]'
    _write_kit(catalog, "automation", "Script a new service.", both)
    _write_kit(catalog, "code-style", "Style.", '["software-development"]')
    _write_kit(catalog, "service-docs", "Document a new service.")
    _write_kit(catalog, "old-notes", "Note a new service.", '["undeclared"]')
    (catalog / "catalog.toml").write_text(
        'mandatory = ["code-style"]\n\n'
        "[domains.network-operations]\n"
        'description = "Routers and internet access."\n\n'
        "[domains.software-development]\n"
        'description = "Web APIs and front ends."\n'
    )
    retrieval_index.clear_caches()
    WordEmbedder.install(monkeypatch)
    settings = SimpleNamespace(**match_settings(tmp_path / "cache"))
    monkeypatch.setattr(resolver, "get_settings", lambda: settings)
    return catalog


_UNTAGGED = {"service-docs", "old-notes"}
_NET = {"net-provisioning", "automation"}
_SOFTWARE = {"web-api", "code-style", "automation"}


def _select(
    tmp_path: Path,
    context: str | None,
    pins: dict[str, str] | None = None,
    backend: _Backend | None = None,
) -> tuple[set[str], ContextFilter, dict]:
    """Return the selected kits, what the context did and the selection."""
    _, selection = select_hybrid(
        "deploy a new service",
        subject=None,
        settings=SimpleNamespace(**match_settings(tmp_path / "cache")),
        backend=backend,
        scope=CallerScope(context, pins or {}),
    )
    names = {c["name"] for c in selection["candidates"]}
    return names, selection["context_filter"], selection


@pytest.mark.parametrize(
    ("context", "kits", "left_out"),
    [
        (
            _NET_TEAM,
            _UNTAGGED | _NET,
            {"software-development": LeftOut(2, 1)},
        ),
        (
            _APP_TEAM,
            _UNTAGGED | _SOFTWARE,
            {"network-operations": LeftOut(1, 0)},
        ),
        (
            _HOUSEHOLD,
            _UNTAGGED,
            {
                "network-operations": LeftOut(2, 0),
                "software-development": LeftOut(3, 1),
            },
        ),
        (
            "Software for routers, with a web API.",
            _UNTAGGED | _NET | _SOFTWARE,
            {},
        ),
    ],
    ids=["one-domain", "the-mandatory-kits-domain", "none", "both"],
)
def test_only_kits_that_fit_the_context_are_candidates(
    domain_catalog: Path,
    tmp_path: Path,
    context: str,
    kits: set[str],
    left_out: dict[str, LeftOut],
) -> None:
    """
    Ensure a context keeps the kits of the domains it fits and those without
    a declared one, drops the others, mandatory ones included, and counts
    them under each of their domains.
    """
    selected, did, _ = _select(tmp_path, context)

    assert selected == kits
    assert did.state == "applied"
    assert did.left_out == left_out


@pytest.mark.parametrize("context", [None, "  "], ids=["none", "blank"])
def test_without_a_context_every_kit_stays(
    domain_catalog: Path, tmp_path: Path, context: str | None
) -> None:
    """Ensure nothing is left out when the caller says nothing."""
    selected, did, _ = _select(tmp_path, context)
    assert selected == _UNTAGGED | _NET | _SOFTWARE
    assert did == ContextFilter()


@pytest.mark.parametrize("broken", ["not-ready", "fails"])
def test_every_kit_stays_when_the_context_cannot_be_judged(
    domain_catalog: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    broken: str,
) -> None:
    """Ensure a missing or failing model keeps every kit and says so: a
    context is no access rule."""
    if broken == "not-ready":
        monkeypatch.setattr("app.embeddings.is_ready", lambda: False)
    else:

        def fail(*_args: object) -> None:
            raise RuntimeError("model gone")

        monkeypatch.setattr(WordEmbedder, "encode", fail)
    selected, did, _ = _select(tmp_path, _HOUSEHOLD)
    assert selected == _UNTAGGED | _NET | _SOFTWARE
    assert did == ContextFilter("skipped")


@pytest.mark.parametrize(
    ("pins", "stays"),
    [(None, False), ({"gateway": "v1"}, True)],
    ids=["unpinned-v2", "pinned-v1"],
)
def test_kit_fits_by_the_major_it_is_served_at(
    domain_catalog: Path,
    tmp_path: Path,
    pins: dict[str, str] | None,
    stays: bool,
) -> None:
    """Ensure the tags of the major the caller gets decide, for all its
    majors, whichever fits the task best."""
    summary = "Deploy a new gateway service."
    _write_kit(domain_catalog, "gateway", summary, '["network-operations"]')
    _write_kit(domain_catalog, "tmp", "Operate.", '["software-development"]')
    (domain_catalog / "tmp" / "v1").rename(domain_catalog / "gateway" / "v2")
    (domain_catalog / "tmp" / "CHANGELOG.md").unlink()
    (domain_catalog / "tmp").rmdir()
    retrieval_index.clear_caches()

    selected, _, _ = _select(tmp_path, _NET_TEAM, pins)

    assert ("gateway" in selected) is stays


def test_rerank_sees_only_the_kits_that_fit(
    domain_catalog: Path, tmp_path: Path
) -> None:
    """Ensure a kit the context left out is no candidate for the LLM."""
    backend = _Backend()
    _select(tmp_path, _NET_TEAM, backend=backend)
    ((_, prompt),) = backend.calls
    assert "net-provisioning" in prompt
    assert "web-api" not in prompt


@pytest.mark.parametrize(
    ("context", "domains"),
    [
        (_APP_TEAM, {"network-operations": {"kits": 1}}),
        (
            _HOUSEHOLD,
            {
                "network-operations": {"kits": 2},
                "software-development": {"kits": 3, "mandatory": 1},
            },
        ),
        (None, None),
    ],
    ids=["some", "all-tagged", "none"],
)
def test_response_names_what_the_context_left_out(
    domain_catalog: Path, context: str | None, domains: dict | None
) -> None:
    """Ensure the response counts the left-out kits by domain and says how to
    get them, and has no such field when nothing was left out."""
    result = resolver.resolve_kits(task="deploy a service", context=context)
    left_out = resolver.slim_response(result).get("left_out_by_context")
    if domains is None:
        assert left_out is None
    else:
        assert left_out == {"domains": domains, "hint": resolver.LEFT_OUT_HINT}


@pytest.mark.parametrize(
    ("network", "software", "only_for"),
    [
        (
            0.3,
            -0.01,
            {
                "web-api": ["software-development"],
                "code-style": ["software-development"],
            },
        ),
        (
            -0.02,
            -0.01,
            {
                "web-api": ["software-development"],
                "code-style": ["software-development"],
                "net-provisioning": ["network-operations"],
                "automation": ["software-development", "network-operations"],
            },
        ),
        (
            None,
            -0.01,
            {
                "web-api": ["software-development"],
                "code-style": ["software-development"],
                "automation": ["software-development"],
            },
        ),
        (0.3, 0.0, {}),
    ],
    ids=["one-domain-unsure", "all-unsure", "other-left-out", "at-the-limit"],
)
def test_the_agent_judges_kits_the_context_fits_only_just(
    domain_catalog: Path,
    monkeypatch: pytest.MonkeyPatch,
    network: float | None,
    software: float,
    only_for: dict[str, list[str]],
) -> None:
    """Ensure kits stay, mandatory ones included, but name their domains when
    none of these fits clearly, and that the response says what to do."""
    scores = {"software-development": software}
    if network is not None:
        scores["network-operations"] = network
    matches = {i: DomainMatch(s, sure=s >= 0) for i, s in scores.items()}
    monkeypatch.setattr(
        "app.context_filter.match_domains", lambda *_a, **_k: matches
    )
    result = resolver.slim_response(
        resolver.resolve_kits(task="deploy a new service", context="Anything.")
    )

    kits = {kit["name"]: kit for kit in result["kits"]}
    assert kits.keys() >= _UNTAGGED | _SOFTWARE
    assert {k: v["only_for"] for k, v in kits.items() if "only_for" in v} == (
        only_for
    )
    if only_for:
        assert result["unsure_by_context"] == {
            "domains": sorted({d for own in only_for.values() for d in own}),
            "hint": resolver.UNSURE_HINT,
        }
    else:
        assert "unsure_by_context" not in result


@pytest.mark.parametrize("score", [-0.01, 0.0], ids=["unsure", "clear"])
def test_an_unsure_kit_is_never_inlined(
    domain_catalog: Path, monkeypatch: pytest.MonkeyPatch, score: float
) -> None:
    """Ensure the best kit comes without its content when the context may not
    fit it, and that the kit finder says the same."""
    monkeypatch.setattr(
        "app.context_filter.match_domains",
        lambda *_a, **_k: {
            "software-development": DomainMatch(score, sure=score >= 0)
        },
    )
    task = "Deploy a new HTTP API service."
    result = resolver.resolve_kits(task=task, context="Anything.")
    preview = resolver.preview_kits(task, context="Anything.")

    clear = score >= 0
    assert result["confidence"] == "medium"
    assert ("always_load_markdown" in result["kits"][0]) is clear
    best = preview["kits"][0]
    assert best["delivery"] == ("inlined" if clear else "listed")
    assert best["only_for"] == ([] if clear else ["software-development"])


def test_kits_of_a_more_distant_domain_come_last(
    domain_catalog: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure a kit that fits the task best does not outrank the others when
    its domain is much further from the context, also at the limit cut."""

    def ranked(*, distant: bool, limit: int = 8) -> list[str]:
        matches = {
            "software-development": DomainMatch(0.1, sure=True),
            "network-operations": DomainMatch(
                0.05, sure=False, distant=distant
            ),
        }
        monkeypatch.setattr(
            "app.context_filter.match_domains", lambda *_a, **_k: matches
        )
        _, selection = select_hybrid(
            "Deploy a new customer VPN service.",
            limit=limit,
            subject=None,
            settings=SimpleNamespace(**match_settings(tmp_path / "cache")),
            backend=None,
            scope=CallerScope("Anything."),
        )
        return [
            c["name"] for c in selection["candidates"] if "mandatory" not in c
        ]

    assert ranked(distant=False)[0] == "net-provisioning"
    assert ranked(distant=True)[-1] == "net-provisioning"
    assert "net-provisioning" not in ranked(distant=True, limit=1)


def test_no_kit_for_the_context_is_no_gap(
    domain_catalog: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure a context that leaves no kit at all does not report one
    missing from the catalog."""
    for kit in _UNTAGGED:
        index = domain_catalog / kit / "v1" / "instructions" / "index.toml"
        index.write_text(
            re.sub(
                "domains = .*",
                'domains = ["network-operations"]',
                index.read_text(),
            )
        )
    retrieval_index.clear_caches()

    result = resolver.resolve_kits(task="plan dinners", context=_HOUSEHOLD)

    assert result["kits"] == []
    assert result["gap"] is None
    assert result["left_out_by_context"]


@pytest.mark.parametrize(
    ("context", "listed"),
    [
        (
            _NET_TEAM,
            {
                "net-provisioning [network-operations]",
                "web-api [software-development]",
                "automation [software-development, network-operations]",
                "service-docs",
                "old-notes",
            },
        ),
        (None, _UNTAGGED | _NET | {"web-api"}),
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
