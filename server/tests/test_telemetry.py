"""
Tests for the OpenTelemetry metrics + traces layer (app/telemetry.py).

These wire in-memory OTEL readers/exporters (no collector, no network), run a
deterministic keyword ``resolve_kits`` and record it (and fetches) through
:mod:`app.selection_metrics`, to assert the right metrics and spans are
emitted — and that no task text or session leaks into either.
"""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

import pytest
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)

from app import resolver, selection_metrics, telemetry


def _write_kit(base: Path) -> None:
    instr = base / "kit-alpha" / "v1" / "instructions"
    instr.mkdir(parents=True)
    sections = [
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
            "always_load": False,
            "body": "## Endpoints\n\nAdd routers and paths.\n",
        },
    ]
    lines = ['summary = "Alpha summary."', ""]
    for section in sections:
        (instr / section["file"]).write_text(section["body"], encoding="utf-8")
        lines += [
            "[[sections]]",
            f'file = "{section["file"]}"',
            f'title = "{section["title"]}"',
            f'gloss = "{section["gloss"]}"',
            f"always_load = {'true' if section['always_load'] else 'false'}",
            "",
        ]
    (instr / "index.toml").write_text("\n".join(lines), encoding="utf-8")


@pytest.fixture()
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Wire a catalog + in-memory OTEL providers and keyword selection."""
    _write_kit(tmp_path)
    monkeypatch.setattr(
        "app.kits.get_settings",
        lambda: type("S", (), {"kits_root": tmp_path})(),
    )
    monkeypatch.setattr(resolver, "_settings_or_none", lambda: None)

    telemetry.reset_for_test()
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    exporter = InMemorySpanExporter()
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))
    settings = type("S", (), {"metrics_section_level": True})()
    telemetry.init_telemetry(
        settings,
        meter_provider=meter_provider,
        tracer_provider=tracer_provider,
    )
    selection_metrics.reset_for_tests()
    yield reader, exporter
    selection_metrics.reset_for_tests()
    telemetry.reset_for_test()


def _points(reader: InMemoryMetricReader) -> dict[str, list[Any]]:
    """Return ``{metric_name: [data_point, ...]}`` from a reader."""
    data = reader.get_metrics_data()
    out: dict[str, list[Any]] = {}
    if data is None:
        return out
    for resource_metric in data.resource_metrics:
        for scope_metric in resource_metric.scope_metrics:
            for metric in scope_metric.metrics:
                out.setdefault(metric.name, []).extend(metric.data.data_points)
    return out


def _resolve_and_record(task: str) -> dict[str, Any]:
    """Resolve *task* and record it as the ``resolve_kits`` tool does."""
    result = resolver.resolve_kits(task=task)
    result["needs_clarification"] = None
    selection_metrics.record_resolve(
        result,
        response_tokens=321,
        session_id="s-1",
        conversation="c-1",
        context="A shop.",
    )
    return result


def test_resolve_emits_core_metrics(harness: Any) -> None:
    """Ensure a recorded resolve emits the per-call metrics."""
    reader, _exporter = harness
    result = _resolve_and_record("add a FastAPI REST endpoint")
    points = _points(reader)

    [calls] = points["qm.resolve.calls"]
    assert calls.value == 1
    assert dict(calls.attributes) == {
        "engine": "bm25",
        "confidence": result["confidence"],
        "needs_clarification": False,
        "context_source": "agent",
        "context_filter": "none",
        "asked_again": False,
    }
    [tokens] = points["qm.resolve.response_tokens"]
    assert (tokens.count, tokens.sum) == (1, 321)
    assert points["qm.resolve.kits"][0].sum == 1
    assert "qm.rerank.duration" not in points


def test_offers_and_linked_fetches_carry_the_rank(harness: Any) -> None:
    """Ensure offers carry their rank and a later fetch the offered rank."""
    reader, _exporter = harness
    _resolve_and_record("add a FastAPI REST endpoint")
    selection_metrics.record_fetch(
        kit="kit-alpha",
        version="v1",
        via="resources/read",
        session_id="s-1",
        section_ids=["endpoints"],
    )
    selection_metrics.record_fetch(
        kit="kit-alpha", version="v1", via="get_kit", session_id="s-2"
    )
    points = _points(reader)

    [offer] = points["qm.kit.offers"]
    assert dict(offer.attributes) == {"kit": "kit-alpha", "rank": "1"}
    fetches = {
        p.attributes["via"]: dict(p.attributes)
        for p in points["qm.kit.fetches"]
    }
    assert fetches["resources/read"]["offered_rank"] == "1"
    # Another session was never offered the kit: a selection miss.
    assert fetches["get_kit"]["offered_rank"] == "none"
    # Section-level metrics are on in this harness.
    [section] = points["qm.section.fetches"]
    assert section.attributes["section_id"] == "endpoints"


def test_followups_and_domains_are_exported_without_names(
    harness: Any,
) -> None:
    """Ensure the exported figures say what became of the offered kits, once
    each, and what the context did, and name no domain that is not
    company-wide."""
    reader, _exporter = harness
    kits = [
        {"name": name, "reasons": [], "mandatory": True}
        for name in ("team/kit", "other")
    ]
    selection_metrics.record_resolve(
        {"kits": kits, "domains": [{"id": "team-secret", "score": 0.5}]},
        response_tokens=1,
        session_id="s-1",
        conversation="c-1",
        context="A shop.",
    )
    for kit, conversation in (
        ("team/kit", "c-1"),
        ("other", None),
        ("other", None),
    ):
        selection_metrics.record_fetch(
            kit=kit,
            version="v1",
            via="get_kit",
            session_id="s-1",
            conversation=conversation,
        )
    points = _points(reader)

    assert {
        (p.attributes["kind"], p.attributes["event"]): p.value
        for p in points["qm.kit.followups"]
    } == {
        ("mandatory", "listed"): 2,
        ("mandatory", "opened"): 1,
        ("mandatory", "maybe_opened"): 1,
    }
    [domain] = points["qm.context.domains"]
    assert dict(domain.attributes) == {"domain": "(other)", "outcome": "fits"}


def test_catalog_gauges_report_the_catalog(harness: Any) -> None:
    reader, _exporter = harness
    # Touch the pipeline so the catalog is loaded at least once.
    resolver.resolve_kits(task="add a FastAPI REST endpoint")
    points = _points(reader)

    [kit_gauge] = points["qm.catalog.kits"]
    assert (kit_gauge.value, dict(kit_gauge.attributes)) == (1, {})
    assert points["qm.catalog.total_tokens"]
    assert points["qm.catalog.always_load_tokens"]


def test_embeddings_gauges_report_warmup_state(
    harness: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import embeddings

    reader, _exporter = harness
    monkeypatch.setattr(embeddings, "is_ready", lambda: True)
    monkeypatch.setattr(embeddings, "warmup_progress", lambda: (7, 9))
    monkeypatch.setattr(embeddings, "warmup_thread_niceness", lambda: 10)

    points = _points(reader)

    assert points["qm.embeddings.ready"][0].value == 1
    assert points["qm.embeddings.warmup_docs_done"][0].value == 7
    assert points["qm.embeddings.warmup_docs_total"][0].value == 9
    assert points["qm.embeddings.warmup_thread_niceness"][0].value == 10


def test_embeddings_niceness_gauge_absent_when_unknown(
    harness: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import embeddings

    reader, _exporter = harness
    monkeypatch.setattr(embeddings, "warmup_thread_niceness", lambda: None)

    points = _points(reader)

    assert "qm.embeddings.warmup_thread_niceness" not in points


def test_resolve_emits_pipeline_spans(harness: Any) -> None:
    _reader, exporter = harness
    resolver.resolve_kits(task="add a FastAPI REST endpoint")
    names = {span.name for span in exporter.get_finished_spans()}
    assert {"resolve.select", "resolve.assemble"} <= names


def test_no_task_text_in_metrics_or_spans(harness: Any) -> None:
    """Ensure neither the task nor the session reaches a label or span."""
    reader, exporter = harness
    task = "add a FastAPI REST endpoint"
    _resolve_and_record(task)
    selection_metrics.record_fetch(
        kit="kit-alpha", version="v1", via="get_kit", session_id="s-1"
    )

    for pts in _points(reader).values():
        for point in pts:
            for value in point.attributes.values():
                assert task not in str(value)
                assert "s-1" not in str(value)

    for span in exporter.get_finished_spans():
        for value in (span.attributes or {}).values():
            assert task not in str(value)


class _FakeResult:
    """Stand-in for an OTLP export-result enum member (has a ``.name``)."""

    def __init__(self, name: str) -> None:
        self.name = name


class _FakeExporter:
    """Exporter double whose ``export`` returns a queued result."""

    def __init__(self, results: list[str]) -> None:
        self._results = list(results)
        self.calls: list[tuple] = []

    def export(self, *args: Any, **kwargs: Any) -> _FakeResult:
        self.calls.append(args)
        return _FakeResult(self._results.pop(0))

    def shutdown(self) -> None:
        """Delegated-through attribute the proxy must expose."""


def test_export_health_empty_without_otlp() -> None:
    telemetry.reset_for_test()
    assert telemetry.export_health() == []


def test_wrapper_records_success_and_failure() -> None:
    telemetry.reset_for_test()
    inner = _FakeExporter(["SUCCESS", "FAILURE"])
    wrapped = telemetry._wrap_exporter("metrics", inner)

    # Configured-but-not-exported shows up immediately with ok=None.
    health = telemetry.export_health()
    assert health == [{"signal": "metrics", "ok": None, "age_seconds": None}]

    wrapped.export({"some": "batch"})
    assert telemetry.export_health()[0]["ok"] is True

    wrapped.export({"some": "batch"})
    entry = telemetry.export_health()[0]
    assert entry["ok"] is False
    assert entry["age_seconds"] is not None and entry["age_seconds"] >= 0.0
    # Non-export attributes delegate to the wrapped exporter.
    wrapped.shutdown()
    assert inner.calls  # export was really delegated


def test_wrapper_records_failure_on_exception() -> None:
    telemetry.reset_for_test()

    class _Boom:
        def export(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("network down")

    wrapped = telemetry._wrap_exporter("traces", _Boom())
    with pytest.raises(RuntimeError):
        wrapped.export(["span"])
    assert telemetry.export_health()[0]["ok"] is False


def test_logging_handler_uses_contrib_without_deprecation() -> None:
    """The stdlib->OTLP bridge must use the non-deprecated contrib handler.

    opentelemetry-sdk 1.43 deprecated its own ``LoggingHandler``; we must build
    the one from opentelemetry-instrumentation-logging and emit no
    ``DeprecationWarning`` doing so.
    """
    from opentelemetry.sdk._logs import LoggerProvider

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        handler = telemetry._build_logging_handler(LoggerProvider())

    assert handler is not None
    assert "instrumentation.logging" in type(handler).__module__


def test_environment_overrides_the_service_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensure ``OTEL_SERVICE_NAME`` replaces the default service name."""
    monkeypatch.delenv("OTEL_SERVICE_NAME", raising=False)
    default = telemetry._resource().attributes["service.name"]
    monkeypatch.setenv("OTEL_SERVICE_NAME", "kits")
    overridden = telemetry._resource().attributes["service.name"]
    assert (default, overridden) == ("quartermaster", "kits")


def test_records_are_noop_before_init() -> None:
    """Recording helpers must be safe to call before init / without OTEL."""
    telemetry.reset_for_test()
    # These must not raise even though no provider/instruments exist yet.
    telemetry.record_gap_request()
    telemetry.record_gap_detected()
    telemetry.record_tool_call("get_kit", True, 1.0)
    telemetry.record_fetch(
        kit="x", via="get_kit", offered_rank="none", section_ids=[]
    )
    telemetry.record_resolve(
        engine="bm25",
        confidence="low",
        needs_clarification=False,
        candidates=0,
        offers=[],
        response_tokens=0,
        rerank=None,
        context={},
    )
    with telemetry.span("noop") as active:
        active.set_attribute("k", "v")
