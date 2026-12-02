"""
Tests for the one-shot ``resolve_kits`` pipeline (lexical baseline).

These cover the deterministic floor: turning a task string into trait
lists with no embeddings/LLM, feeding the existing ``select_kits_v2``
scorer unchanged, and assembling the hybrid response (recommendation +
inlined ``always_load`` content + on-demand section ids).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app import resolver, session_ledger
from app.config import PinProfile
from app.identity import reset_identity, set_identity


def _write_kit_version(
    base: Path,
    kit: str,
    ver: str,
    summary: str,
    sections: list[dict],
) -> None:
    instr = base / kit / ver / "instructions"
    instr.mkdir(parents=True)
    lines = [f'summary = "{summary}"', ""]
    for s in sections:
        (instr / s["file"]).write_text(s["body"], encoding="utf-8")
        lines += [
            "[[sections]]",
            f'file = "{s["file"]}"',
            f'title = "{s["title"]}"',
            f'gloss = "{s.get("gloss", s["title"])}"',
            f"always_load = {'true' if s.get('always_load') else 'false'}",
            "",
        ]
    (instr / "index.toml").write_text("\n".join(lines), encoding="utf-8")


def _write_manifest(base: Path, kit: str, manifest: dict) -> None:
    (base / kit / "applicability.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )


@pytest.fixture()
def kit_root(tmp_path: Path) -> Path:
    _write_kit_version(
        tmp_path,
        "kit-alpha",
        "v1",
        summary="Alpha summary.",
        sections=[
            {
                "file": "invariant.md",
                "title": "Architecture invariants",
                "gloss": "Non-negotiables for FastAPI layering",
                "always_load": True,
                "body": "## Invariants\n\nKeep it layered.\n",
            },
            {
                "file": "endpoints.md",
                "title": "REST endpoints",
                "gloss": "How to add a REST API endpoint route",
                "body": "## Endpoints\n\nAdd routers.\n",
            },
            {
                "file": "testing.md",
                "title": "Testing",
                "gloss": "Pytest setup and fixtures",
                "body": "## Testing\n\nUse pytest.\n",
            },
        ],
    )
    _write_manifest(
        tmp_path,
        "kit-alpha",
        {
            "kit_type": "module",
            "summary": "FastAPI backend guidance for Python services.",
            "domains": ["api-design", "backend"],
            "languages": ["python"],
            "frameworks": ["fastapi"],
            "contexts": ["backend"],
            "requires": {
                "languages": [],
                "frameworks": [],
                "capabilities": [],
                "contexts": [],
            },
            "excludes": {
                "languages": [],
                "frameworks": [],
                "capabilities": [],
                "contexts": [],
            },
            "optional_signals": ["rest-api", "async"],
            "related_kits": [],
            "priority": 70,
        },
    )
    return tmp_path


@pytest.fixture(autouse=True)
def _use_kit_root(
    kit_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_settings = type(
        "S",
        (),
        {
            "kits_root": kit_root,
            "private_kits_root": tmp_path / "private-kits",
        },
    )()
    monkeypatch.setattr("app.kits.get_settings", lambda: fake_settings)
    # Authenticated-caller resolves also consult the private-kit overlay,
    # which reads settings independently of app.kits.get_settings.
    monkeypatch.setattr("app.private_kits.get_settings", lambda: fake_settings)
    # No embeddings, no LLM: force the lexical floor for these tests.
    monkeypatch.setattr(resolver, "_build_trait_engines", lambda: [])
    # Isolate the in-memory session dedup ledger between tests.
    session_ledger.reset_for_tests()


def test_empty_task_raises() -> None:
    with pytest.raises(ValueError):
        resolver.resolve_kits(task="   ")


def test_empty_task_result_has_the_response_shape() -> None:
    """
    Ensure the empty-task result carries every key of a real resolve.
    """
    real = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    assert set(resolver.empty_task_result()) == set(real)


def test_response_has_full_schema() -> None:
    out = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    assert out["engine"] == "lexical"
    assert set(out) >= {
        "engine",
        "inferred_traits",
        "confidence",
        "coverage",
        "broadening_recommended",
        "kits",
        "warnings",
        "gap",
    }
    traits = out["inferred_traits"]
    assert set(traits) >= {
        "languages",
        "frameworks",
        "capabilities",
        "contexts",
        "provenance",
    }


def test_gap_is_none_when_traits_were_inferred() -> None:
    # A task with a real trait match must never even reach the catalog-recall
    # check (no wasted cost on the normal, well-covered path).
    def _boom(**kwargs):
        raise AssertionError(
            "detect_gap must not run when traits were inferred"
        )

    import app.gap as gap_module

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(gap_module, "detect_gap", _boom)
        mp.setattr(resolver, "detect_gap", _boom)
        out = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    assert out["gap"] is None


def test_gap_detected_surfaces_in_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.gap import GapSignal

    signal = GapSignal(
        task="train a pytorch model on GPUs",
        best_recall_score=0.05,
        matched_traits=["python"],
        reason="no-catalog-match",
    )
    monkeypatch.setattr(resolver, "detect_gap", lambda **_: signal)

    calls: list[str] = []
    monkeypatch.setattr(
        resolver.telemetry, "record_gap_detected", lambda: calls.append("x")
    )

    out = resolver.resolve_kits(task="train a pytorch model on GPUs")
    assert out["gap"] is not None
    assert out["gap"]["detected"] is True
    assert out["gap"]["reason"] == "no-catalog-match"
    assert out["gap"]["discovered_traits"] == ["python"]
    assert out["gap"]["recall_score"] == 0.05
    assert out["gap"]["suggested_summary"] == "train a pytorch model on GPUs"
    assert calls == ["x"]


def test_gap_none_when_detect_gap_finds_a_real_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The catalog-recall pass found a real match -> not a gap, and the
    # telemetry counter must not fire.
    monkeypatch.setattr(resolver, "detect_gap", lambda **_: None)

    calls: list[str] = []
    monkeypatch.setattr(
        resolver.telemetry, "record_gap_detected", lambda: calls.append("x")
    )

    out = resolver.resolve_kits(task="train a pytorch model on GPUs")
    assert out["gap"] is None
    assert calls == []


def test_gap_file_hint_reflects_backend_availability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.gap import GapSignal

    signal = GapSignal(
        task="train a pytorch model on GPUs",
        best_recall_score=0.0,
        matched_traits=[],
        reason="no-catalog-match",
    )
    monkeypatch.setattr(resolver, "detect_gap", lambda **_: signal)

    monkeypatch.setattr(resolver, "gap_tools_enabled", lambda: False)
    out = resolver.resolve_kits(task="train a pytorch model on GPUs")
    assert "No issue backend configured" in out["gap"]["file_hint"]

    monkeypatch.setattr(resolver, "gap_tools_enabled", lambda: True)
    out = resolver.resolve_kits(task="train a pytorch model on GPUs")
    assert "request_clarification_or_addition" in out["gap"]["file_hint"]


def test_gap_suggested_title_is_truncated_for_long_tasks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.gap import GapSignal

    long_task = "train a pytorch model on GPUs " * 10
    signal = GapSignal(
        task=long_task,
        best_recall_score=0.0,
        matched_traits=[],
        reason="no-catalog-match",
    )
    monkeypatch.setattr(resolver, "detect_gap", lambda **_: signal)

    out = resolver.resolve_kits(task=long_task)
    assert len(out["gap"]["suggested_title"]) <= 80
    assert out["gap"]["suggested_summary"] == long_task


def test_lexical_infers_framework_from_task_text() -> None:
    out = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    assert "fastapi" in out["inferred_traits"]["frameworks"]
    # provenance records the source for each inferred trait
    sources = {p["source"] for p in out["inferred_traits"]["provenance"]}
    assert sources == {"lexical"}
    values = {p["value"] for p in out["inferred_traits"]["provenance"]}
    assert "fastapi" in values


def test_hybrid_assembly_inlines_always_load_and_lists_rest() -> None:
    out = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    kits = {k["name"]: k for k in out["kits"]}
    assert "kit-alpha" in kits
    alpha = kits["kit-alpha"]
    # always_load content is inlined...
    assert "Keep it layered." in alpha["always_load_markdown"]
    offered = {s["id"]: s for s in alpha["fetch_on_demand"]}
    # ...and the always_load section is not offered for on-demand fetch.
    assert "invariant" not in offered
    # the relevant non-always_load section ("endpoints") is offered, carrying
    # a title and gloss so the agent can decide without a get_kit_outline call.
    assert "endpoints" in offered
    assert offered["endpoints"]["title"]
    assert offered["endpoints"]["gloss"]
    # the slim shape drops the standalone descriptor list.
    assert "sections" not in alpha


def test_irrelevant_sections_are_not_offered() -> None:
    # "testing" has no lexical overlap with the task -> not surfaced.
    out = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    alpha = {k["name"]: k for k in out["kits"]}["kit-alpha"]
    offered_ids = [s["id"] for s in alpha["fetch_on_demand"]]
    assert "testing" not in offered_ids


def test_max_sections_per_kit_bounds_on_demand_list() -> None:
    out = resolver.resolve_kits(
        task="add a FastAPI REST endpoint route api", max_sections_per_kit=1
    )
    alpha = {k["name"]: k for k in out["kits"]}["kit-alpha"]
    assert len(alpha["fetch_on_demand"]) <= 1


def test_scorer_is_called_with_inferred_traits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict = {}

    real = resolver.select_kits_v2

    def _spy(**kwargs):
        captured.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(resolver, "select_kits_v2", _spy)
    resolver.resolve_kits(task="add a FastAPI REST endpoint")
    assert "fastapi" in captured["frameworks"]


def test_local_store_records_authenticated_subject_and_traits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.identity import reset_identity, set_identity

    captured: dict = {}
    monkeypatch.setattr(
        resolver.local_store,
        "record_resolve",
        lambda **kwargs: captured.update(kwargs),
    )

    tokens = set_identity("alice", "Alice")
    try:
        resolver.resolve_kits(task="add a FastAPI REST endpoint")
    finally:
        reset_identity(tokens)

    assert captured["subject"] == "alice"
    traits = json.loads(captured["traits_json"])
    assert "fastapi" in traits["frameworks"]


def test_local_store_records_no_subject_when_unauthenticated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict = {}
    monkeypatch.setattr(
        resolver.local_store,
        "record_resolve",
        lambda **kwargs: captured.update(kwargs),
    )

    resolver.resolve_kits(task="add a FastAPI REST endpoint")
    assert captured["subject"] is None


def _fake_memory_settings(**overrides):
    base = dict(
        user_memory_enabled=True,
        user_memory_store_path="/tmp/does-not-matter.toml",
        user_memory_ttl_seconds=3600,
        user_memory_half_life_days=30.0,
        user_memory_top_domains=5,
        user_memory_top_kits=5,
        user_memory_top_languages=3,
        user_memory_top_frameworks=3,
    )
    base.update(overrides)
    return type("S", (), base)()


def test_memory_nudge_applied_when_authenticated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.identity import reset_identity, set_identity

    monkeypatch.setattr(resolver, "get_settings", _fake_memory_settings)
    monkeypatch.setattr(resolver.local_store, "get_store", lambda: object())
    monkeypatch.setattr(
        "app.resolver.user_memory.get_or_build",
        lambda *a, **k: {"top_kits": ["kit-alpha"]},
    )

    def fake_nudge(candidates, profile):
        assert profile == {"top_kits": ["kit-alpha"]}
        return [{**c, "score": 999} for c in candidates]

    monkeypatch.setattr(resolver, "apply_memory_nudge", fake_nudge)

    tokens = set_identity("alice", "Alice")
    try:
        out = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    finally:
        reset_identity(tokens)

    assert out["kits"][0]["score"] == 999


def test_memory_nudge_skipped_when_unauthenticated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(resolver, "get_settings", _fake_memory_settings)
    monkeypatch.setattr(resolver.local_store, "get_store", lambda: object())

    def _boom(*a, **k):
        raise AssertionError(
            "apply_memory_nudge must not run when unauthenticated"
        )

    monkeypatch.setattr(resolver, "apply_memory_nudge", _boom)

    resolver.resolve_kits(task="add a FastAPI REST endpoint")  # must not raise


def test_memory_nudge_skipped_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.identity import reset_identity, set_identity

    monkeypatch.setattr(
        resolver,
        "get_settings",
        lambda: _fake_memory_settings(user_memory_enabled=False),
    )

    def _boom(*a, **k):
        raise AssertionError("apply_memory_nudge must not run when disabled")

    monkeypatch.setattr(resolver, "apply_memory_nudge", _boom)

    tokens = set_identity("alice", "Alice")
    try:
        resolver.resolve_kits(task="add a FastAPI REST endpoint")
    finally:
        reset_identity(tokens)


def test_memory_nudge_skipped_when_no_local_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.identity import reset_identity, set_identity

    monkeypatch.setattr(resolver, "get_settings", _fake_memory_settings)
    monkeypatch.setattr(resolver.local_store, "get_store", lambda: None)

    def _boom(*a, **k):
        raise AssertionError("apply_memory_nudge must not run without a store")

    monkeypatch.setattr(resolver, "apply_memory_nudge", _boom)

    tokens = set_identity("alice", "Alice")
    try:
        # must not raise
        resolver.resolve_kits(task="add a FastAPI REST endpoint")
    finally:
        reset_identity(tokens)


def test_memory_nudge_tolerates_settings_validation_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pydantic import ValidationError

    from app.identity import reset_identity, set_identity

    def _raise():
        raise ValidationError.from_exception_data("Settings", [])

    monkeypatch.setattr(resolver, "get_settings", _raise)

    def _boom(*a, **k):
        raise AssertionError(
            "apply_memory_nudge must not run on settings error"
        )

    monkeypatch.setattr(resolver, "apply_memory_nudge", _boom)

    tokens = set_identity("alice", "Alice")
    try:
        # must not raise
        resolver.resolve_kits(task="add a FastAPI REST endpoint")
    finally:
        reset_identity(tokens)


# ---------------------------------------------------------------------------
# Version pinning in the one-shot resolve pipeline
# ---------------------------------------------------------------------------


def _add_kit_alpha_v2(kit_root: Path) -> None:
    """Promote the fixture's single-version kit-alpha to v1 + v2 + changelog."""
    _write_kit_version(
        kit_root,
        "kit-alpha",
        "v2",
        summary="Alpha v2 summary.",
        sections=[
            {
                "file": "invariant.md",
                "title": "Architecture invariants",
                "gloss": "Non-negotiables for FastAPI layering",
                "always_load": True,
                "body": "## Invariants\n\nKeep it layered (v2).\n",
            },
            {
                "file": "endpoints.md",
                "title": "REST endpoints",
                "gloss": "How to add a REST API endpoint route",
                "body": "## Endpoints\n\nAdd routers (v2).\n",
            },
        ],
    )
    (kit_root / "kit-alpha" / "CHANGELOG.md").write_text(
        "# Changelog: kit-alpha\n\n"
        "## v2.0.0 — Major refactor\n\n"
        "- Replaced the authentication flow (breaking).\n\n"
        "## v1.0.0 — Initial\n\n- Initial release.\n",
        encoding="utf-8",
    )


def _alpha(out: dict) -> dict:
    return next(k for k in out["kits"] if k["name"] == "kit-alpha")


def test_unpinned_multi_version_serves_earliest_with_advisory(
    kit_root: Path,
) -> None:
    _add_kit_alpha_v2(kit_root)
    out = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    alpha = _alpha(out)
    assert alpha["version"] == "v1"
    assert (
        "v2" in alpha["always_load_markdown"]
        or "layered" in (alpha["always_load_markdown"])
    )
    advisory = alpha["version_advisory"]
    assert advisory["reason"] == "unpinned-multi-version"
    assert advisory["latest_version"] == "v2"
    assert [c["version"] for c in advisory["breaking_changes"]] == ["v2.0.0"]
    assert advisory["user_facing_warning"] is True


def test_advisory_is_listed_as_pending_decision(kit_root: Path) -> None:
    """
    Ensure a kit whose advisory awaits a decision is summarised top-level.
    """
    _add_kit_alpha_v2(kit_root)
    out = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    assert out["pending_decisions"] == [
        {"kit": "kit-alpha", "action_required": "confirm_and_pin"}
    ]


def test_pinned_kit_has_no_pending_decision(kit_root: Path) -> None:
    """
    Ensure a pinned kit leaves nothing to decide.
    """
    _add_kit_alpha_v2(kit_root)
    out = resolver.resolve_kits(
        task="add a FastAPI REST endpoint", pins={"kit-alpha": "v2"}
    )
    assert out["pending_decisions"] == []


def test_pin_selects_that_version_without_advisory(kit_root: Path) -> None:
    _add_kit_alpha_v2(kit_root)
    out = resolver.resolve_kits(
        task="add a FastAPI REST endpoint",
        pins={"kit-alpha": "v2"},
    )
    alpha = _alpha(out)
    assert alpha["version"] == "v2"
    assert "version_advisory" not in alpha
    # v2's always-load content is what gets inlined.
    assert "v2" in alpha["always_load_markdown"]


def test_caller_pins_combine_with_profile_policy(
    kit_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure caller pins win over a matching profile in a full resolve."""
    _add_kit_alpha_v2(kit_root)
    profile = PinProfile.model_validate(
        {
            "name": "platform",
            "match": {"claim": "azp", "value": "platform"},
            "unpinned": "latest",
        }
    )
    settings = type(
        "S",
        (),
        {
            "kits_root": kit_root,
            "private_kits_root": tmp_path / "private-kits",
            "unpinned_policy": "earliest",
            "pin_profiles": [profile],
            "version_policy": lambda self: {},
        },
    )()
    monkeypatch.setattr("app.kits.get_settings", lambda: settings)
    tokens = set_identity(None, None, {"azp": "platform"})
    try:
        by_profile = _alpha(resolver.resolve_kits(task=_TASK))
        by_caller = _alpha(
            resolver.resolve_kits(task=_TASK, pins={"kit-alpha": "v1"})
        )
    finally:
        reset_identity(tokens)
    # The profile's "latest" policy serves v2 with nothing to advise...
    assert by_profile["version"] == "v2"
    assert "version_advisory" not in by_profile
    # ...and the caller's own pin holds the kit back on v1.
    assert by_caller["version"] == "v1"
    assert "version_advisory" not in by_caller


def test_single_version_kit_has_no_advisory(kit_root: Path) -> None:
    # kit-alpha is single-version in the base fixture.
    out = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    alpha = _alpha(out)
    assert alpha["version"] == "v1"
    assert "version_advisory" not in alpha


# --- Session-scoped dedup ---------------------------------------------------

_TASK = "add a FastAPI REST endpoint"


def _dedup_settings(*, enabled: bool = True) -> object:
    """Minimal stand-in settings enabling/disabling resolve dedup."""
    return type(
        "S",
        (),
        {
            "resolve_dedup_enabled": enabled,
            "resolve_dedup_ttl_seconds": 3600,
            "resolve_dedup_max_sessions": 2048,
        },
    )()


def test_dedup_suppresses_always_load_on_repeat_same_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(resolver, "get_settings", lambda: _dedup_settings())
    first = _alpha(resolver.resolve_kits(task=_TASK, session_id="s-1"))
    assert "Keep it layered." in first["always_load_markdown"]
    assert "already_delivered" not in first

    second = _alpha(resolver.resolve_kits(task=_TASK, session_id="s-1"))
    # Already delivered this session -> not re-inlined...
    assert second["always_load_markdown"] == ""
    # ...surfaced as a self-healing re-fetch pointer instead.
    delivered = {e["id"]: e for e in second["already_delivered"]}
    assert "invariant" in delivered
    assert (
        'get_kit("kit-alpha", sections=["invariant"])'
        in delivered["invariant"]["note"]
    )


def test_dedup_different_session_still_inlines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(resolver, "get_settings", lambda: _dedup_settings())
    _alpha(resolver.resolve_kits(task=_TASK, session_id="s-1"))
    other = _alpha(resolver.resolve_kits(task=_TASK, session_id="s-2"))
    # A fresh session is a fresh context window: inline in full again.
    assert "Keep it layered." in other["always_load_markdown"]
    assert "already_delivered" not in other


def test_dedup_disabled_flag_always_inlines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        resolver, "get_settings", lambda: _dedup_settings(enabled=False)
    )
    resolver.resolve_kits(task=_TASK, session_id="s-1")
    second = _alpha(resolver.resolve_kits(task=_TASK, session_id="s-1"))
    assert "Keep it layered." in second["always_load_markdown"]
    assert "already_delivered" not in second


def test_dedup_no_session_id_always_inlines(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(resolver, "get_settings", lambda: _dedup_settings())
    # The eval runner / a client without a session pass no session_id.
    resolver.resolve_kits(task=_TASK)
    second = _alpha(resolver.resolve_kits(task=_TASK))
    assert "Keep it layered." in second["always_load_markdown"]
    assert "already_delivered" not in second


def test_dedup_keys_on_version(
    monkeypatch: pytest.MonkeyPatch, kit_root: Path
) -> None:
    monkeypatch.setattr(resolver, "get_settings", lambda: _dedup_settings())
    _add_kit_alpha_v2(kit_root)
    # Deliver v1's always_load, then resolve v2 in the same session.
    resolver.resolve_kits(task=_TASK, pins={"kit-alpha": "v1"}, session_id="s")
    v2 = _alpha(
        resolver.resolve_kits(
            task=_TASK, pins={"kit-alpha": "v2"}, session_id="s"
        )
    )
    # A different major is a different ledger key -> still inlined.
    assert "v2" in v2["always_load_markdown"]
    assert "already_delivered" not in v2


def test_dedup_reports_suppressed_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(resolver, "get_settings", lambda: _dedup_settings())
    recorded: list[int] = []
    monkeypatch.setattr(
        resolver.telemetry,
        "record_resolve",
        lambda **kw: recorded.append(kw.get("suppressed_tokens", 0)),
    )
    resolver.resolve_kits(task=_TASK, session_id="s-1")
    resolver.resolve_kits(task=_TASK, session_id="s-1")
    # First resolve suppresses nothing; the repeat suppresses the always_load.
    assert recorded[0] == 0
    assert recorded[1] > 0


def test_dedup_never_suppresses_undelivered_section(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Safety invariant: a section is only ever suppressed after being inlined
    # at least once this session. A brand-new session never suppresses, even
    # after another session delivered the same kit.
    monkeypatch.setattr(resolver, "get_settings", lambda: _dedup_settings())
    resolver.resolve_kits(task=_TASK, session_id="s-1")
    fresh = _alpha(resolver.resolve_kits(task=_TASK, session_id="s-2"))
    assert "Keep it layered." in fresh["always_load_markdown"]
    assert "already_delivered" not in fresh


def test_dedup_ledger_error_degrades_to_full_inline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(resolver, "get_settings", lambda: _dedup_settings())

    class _Boom:
        def filter_already_delivered(self, *a, **k):
            raise RuntimeError("ledger down")

        def record_delivered(self, *a, **k):
            raise RuntimeError("ledger down")

    monkeypatch.setattr(resolver, "_dedup_ledger", lambda _sid: _Boom())
    # filter_already_delivered raising must not break the resolve; the ledger
    # contract returns "all fresh" on error, but even a hard raise is caught
    # by the resolver falling back to full inline.
    out = _alpha(resolver.resolve_kits(task=_TASK, session_id="s-1"))
    assert "Keep it layered." in out["always_load_markdown"]


# ---------------------------------------------------------------------------
# requires_tools
# ---------------------------------------------------------------------------


def _set_requires_tools(kit_root: Path, kit: str, tools: list[str]) -> None:
    path = kit_root / kit / "applicability.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["requires_tools"] = tools
    path.write_text(json.dumps(manifest), encoding="utf-8")


def test_kit_without_requires_tools_has_no_field(kit_root: Path) -> None:
    out = resolver.resolve_kits(task="add a FastAPI REST endpoint")
    assert out["requires_tools"] == []
    assert all("requires_tools" not in kit for kit in out["kits"])


def test_requires_tools_is_per_kit_and_a_sorted_union(kit_root: Path) -> None:
    shutil.copytree(kit_root / "kit-alpha", kit_root / "kit-gamma")
    _set_requires_tools(kit_root, "kit-alpha", ["mail.send", "files/read"])
    _set_requires_tools(kit_root, "kit-gamma", ["files/read", "calendar.add"])

    out = resolver.resolve_kits(task="add a FastAPI REST endpoint")

    kits = {k["name"]: k for k in out["kits"]}
    assert kits["kit-alpha"]["requires_tools"] == ["mail.send", "files/read"]
    assert kits["kit-gamma"]["requires_tools"] == ["files/read", "calendar.add"]
    assert out["requires_tools"] == ["calendar.add", "files/read", "mail.send"]


# ---------------------------------------------------------------------------
# Explicit traits
# ---------------------------------------------------------------------------


def test_explicit_traits_skip_inference_and_gap_detection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Ensure given traits select kits without inference or gap detection.
    """

    def _boom(*args, **kwargs):
        raise AssertionError("must not run with explicit traits")

    monkeypatch.setattr(resolver, "_infer", _boom)
    monkeypatch.setattr(resolver, "detect_gap", _boom)
    out = resolver.resolve_kits(
        task="add a REST endpoint", traits={"frameworks": ["fastapi"]}
    )
    assert [k["name"] for k in out["kits"]] == ["kit-alpha"]
    assert out["engine"] == "explicit"
    assert out["inferred_traits"]["frameworks"] == ["fastapi"]
    assert out["inferred_traits"]["provenance"] == [
        {"category": "frameworks", "value": "fastapi", "source": "explicit"}
    ]


def test_explicit_traits_select_only_by_those_traits() -> None:
    """
    Ensure the task text does not add traits when traits are given.
    """
    out = resolver.resolve_kits(
        task="add a FastAPI REST endpoint", traits={"languages": ["rust"]}
    )
    traits = out["inferred_traits"]
    assert (traits["languages"], traits["frameworks"]) == (["rust"], [])


def test_explicit_traits_rank_sections_by_task() -> None:
    """
    Ensure a task still ranks the on-demand sections under explicit traits.
    """
    out = resolver.resolve_kits(
        task="add a REST endpoint route", traits={"frameworks": ["fastapi"]}
    )
    alpha = out["kits"][0]
    assert [s["id"] for s in alpha["fetch_on_demand"]] == ["endpoints"]


def test_explicit_traits_without_task_offer_sections_in_kit_order() -> None:
    """
    Ensure an empty task with traits offers every other section in order.
    """
    out = resolver.resolve_kits(
        task="", traits={"frameworks": ["fastapi"]}, max_sections_per_kit=8
    )
    alpha = out["kits"][0]
    assert "Keep it layered." in alpha["always_load_markdown"]
    assert [s["id"] for s in alpha["fetch_on_demand"]] == [
        "endpoints",
        "testing",
    ]


def test_explicit_traits_are_cleaned() -> None:
    """
    Ensure blank and duplicate trait values are dropped.
    """
    traits = resolver.explicit_traits(
        {"frameworks": [" fastapi ", "fastapi", ""], "contexts": []}
    )
    assert (traits.frameworks, traits.contexts, traits.languages) == (
        ["fastapi"],
        [],
        [],
    )


@pytest.mark.parametrize(
    "traits",
    [
        {"runtimes": ["python"]},
        {"languages": "python"},
        {"languages": [1]},
    ],
)
def test_malformed_traits_raise(traits: dict) -> None:
    """
    Ensure an unknown category or a non-list-of-strings value is rejected.
    """
    with pytest.raises(ValueError, match="trait"):
        resolver.resolve_kits(task="x", traits=traits)
