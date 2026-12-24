"""
OpenTelemetry metrics + traces for Quartermaster.

This module is the single place that knows about OpenTelemetry. It builds the
providers, declares every instrument, and exposes small, defensive recording
helpers that the rest of the app calls. Telemetry must never break a request:
every public helper swallows its own errors and degrades to a no-op.

**What it measures** (see ``docs/operator/observability.md`` for the full
reference and KPI recipes). The headline questions are *does selection offer
the kits agents go on to fetch* and *how many tokens does a resolve cost*:

- ``qm.resolve.{calls,candidates,kits,response_tokens}`` — per resolve: the
  engine, whether a clarification is pending, the retrieval candidates, the
  kits offered and the response size.
- ``qm.rerank.duration`` — LLM rerank latency by outcome (``changed``,
  ``unchanged``, ``failed``).
- ``qm.kit.offers`` / ``qm.kit.fetches`` — which kits are offered at which
  rank, and which are fetched afterwards, with the rank they were offered at
  (:mod:`app.selection_metrics` links a fetch to its offer).
- ``qm.section.fetches`` — per-section fetches (opt-in).
- ``qm.catalog.*`` observable gauges — catalog mass (kits, sections, total
  tokens, always-load tokens).
- ``qm.tool.{calls,duration}`` — per-tool latency (every MCP tool).
- ``qm.embeddings.*`` observable gauges — background warmup readiness, kit
  document embed progress, and the warmup thread's live OS niceness.

**Privacy**: no task text is ever recorded, and no caller identity is a
metric label. Kit names and section ids come from the catalog, ranks are
bounded by the ``resolve_kits`` limit.

**Configuration**: OTLP push is driven by the standard ``OTEL_*`` env vars read
by the SDK directly; the Prometheus pull endpoint is gated by
``QM_METRICS_PROMETHEUS_ENABLED``. With nothing configured, metrics use a no-op
meter and traces a no-op tracer — the instrumentation code still runs but emits
nothing. The whole layer is inert when the optional ``telemetry`` extra (and
thus OpenTelemetry) is not installed.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import time
import warnings
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal, cast

from app.tokens import count_tokens, estimate_tokens_from_bytes
from app.version import app_version

logger = logging.getLogger(__name__)

#: Whether the agent passed a context with a ``resolve_kits`` call.
ContextSource = Literal["none", "agent"]

try:
    from opentelemetry import metrics, trace

    # The logs signal lives under ``_logs`` (note the underscore) — unlike
    # metrics/traces it is not yet declared stable, so OTel keeps it in a
    # private-namespaced module as a "this API may still change" marker. These
    # are the documented public symbols (listed in ``opentelemetry._logs.
    # __all__``); there is no non-underscore alias to import instead. If a
    # future OTel release graduates logs, this import moves — the surrounding
    # ImportError guard degrades telemetry to inert rather than crashing.
    from opentelemetry._logs import (
        set_logger_provider as _set_logger_provider,
    )
    from opentelemetry.metrics import Observation

    # NB: only the SDK's ``LoggingHandler`` is deprecated (opentelemetry-sdk
    # 1.43+ tells you to use the one from opentelemetry-instrumentation-logging
    # instead); ``LoggerProvider`` and ``BatchLogRecordProcessor`` are not, so
    # they stay here. The stdlib-logging bridge handler is imported lazily in
    # ``_build_logging_handler`` so log export can degrade independently.
    from opentelemetry.sdk._logs import LoggerProvider
    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    _OTEL_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised only without the extra
    _OTEL_AVAILABLE = False
    logger.info(
        "OpenTelemetry not installed (telemetry extra); metrics, traces "
        "and logs are inert."
    )


# ---------------------------------------------------------------------------
# Module state (instruments + provider handles + caches)
# ---------------------------------------------------------------------------

_initialized: bool = False
_section_level: bool = False
_prometheus_enabled: bool = False
# Track whether we have actually installed each global provider. A reader-less
# init (no exporters configured) sets nothing, so a later init that *does* have
# exporters can still install the real provider (OTEL only honours the first
# successful set_*_provider call per process).
_meter_provider_set: bool = False
_tracer_provider_set: bool = False
_logger_provider_set: bool = False

_meter: Any = None
_tracer: Any = None
_instr_meter: Any = None  # identity of the meter instruments were built from

# Counters / histograms (created in _create_instruments).
_tool_calls: Any = None
_tool_duration: Any = None
_resolve_calls: Any = None
_resolve_candidates: Any = None
_resolve_kits: Any = None
_resolve_response_tokens: Any = None
_rerank_duration: Any = None
_kit_offers: Any = None
_kit_fetches: Any = None
_section_fetches: Any = None
_kit_followups: Any = None
_context_domains: Any = None
_gap_requested: Any = None
_gap_detected: Any = None

# Fingerprint-keyed catalog stats cache.
_stats_cache: tuple[str, _CatalogStats] | None = None

# Passive OTLP export health, read by ``/healthz``. One entry per OTLP signal
# whose exporter is installed; the value records the outcome of the SDK's most
# recent *real* export (the batch/periodic processors call ``export`` on their
# own schedule — the health probe itself sends nothing). A key's presence means
# an OTLP exporter exists for that signal; ``ok`` is ``None`` until the first
# export attempt.
_export_state: dict[str, _ExportState] = {}


# ---------------------------------------------------------------------------
# Initialisation
# ---------------------------------------------------------------------------


def init_telemetry(
    settings: Any,
    *,
    meter_provider: Any = None,
    tracer_provider: Any = None,
) -> None:
    """
    Configure metrics, traces, and logs. Idempotent and safe to call repeatedly.

    In production (no providers passed) this builds and globally registers a
    ``MeterProvider``, ``TracerProvider``, and ``LoggerProvider`` exactly once,
    driven by *settings* and the standard ``OTEL_*`` env vars. The
    ``LoggerProvider`` also installs a ``LoggingHandler`` on the root logger so
    all ``logging.getLogger(...)`` calls flow to OTLP alongside traces. Tests
    pass ``meter_provider`` / ``tracer_provider`` (e.g. backed by in-memory
    readers/exporters) to capture output without touching global state.

    :param settings: Application settings (reads the ``metrics_*`` toggles).
    :param meter_provider: Optional injected meter provider (tests).
    :param tracer_provider: Optional injected tracer provider (tests).
    """
    global _meter, _tracer, _initialized, _section_level
    if not _OTEL_AVAILABLE:
        return
    _section_level = bool(getattr(settings, "metrics_section_level", False))

    injected = meter_provider is not None or tracer_provider is not None
    if injected:
        _meter = (
            meter_provider.get_meter("quartermaster")
            if meter_provider is not None
            else metrics.get_meter("quartermaster")
        )
        _tracer = (
            tracer_provider.get_tracer("quartermaster")
            if tracer_provider is not None
            else trace.get_tracer("quartermaster")
        )
    else:
        _ensure_global_providers(settings)
        _meter = metrics.get_meter("quartermaster")
        _tracer = trace.get_tracer("quartermaster")

    _create_instruments(_meter)
    _initialized = True


def _ensure_global_providers(settings: Any) -> None:
    """Install the global providers (production path).

    Each provider is installed at most once, but a reader-less attempt leaves
    the slot open so a later, exporter-configured init can still install it.
    """
    global _meter_provider_set, _tracer_provider_set, _logger_provider_set
    if not _meter_provider_set:
        meter_provider = _build_meter_provider(settings)
        if meter_provider is not None:
            metrics.set_meter_provider(meter_provider)
            _meter_provider_set = True
    if not _tracer_provider_set:
        tracer_provider = _build_tracer_provider(settings)
        if tracer_provider is not None:
            trace.set_tracer_provider(tracer_provider)
            _tracer_provider_set = True
    if not _logger_provider_set:
        logger_provider = _build_logger_provider(settings)
        if logger_provider is not None:
            handler = _build_logging_handler(logger_provider)
            if handler is not None:
                _set_logger_provider(logger_provider)
                logging.getLogger().addHandler(handler)
                _logger_provider_set = True
            else:
                # No handler to bridge stdlib logging -> OTLP: drop the logs
                # signal so /healthz does not advertise a dead exporter.
                _export_state.pop("logs", None)
    active = [
        s
        for s, flag in [
            ("metrics", _meter_provider_set),
            ("traces", _tracer_provider_set),
            ("logs", _logger_provider_set),
        ]
        if flag
    ]
    inactive = [
        s
        for s, flag in [
            ("metrics", _meter_provider_set),
            ("traces", _tracer_provider_set),
            ("logs", _logger_provider_set),
        ]
        if not flag
    ]
    if active:
        logger.info("OTLP signals active: %s", ", ".join(active))
    if inactive:
        logger.info(
            "OTLP signals inactive (no endpoint configured): %s",
            ", ".join(inactive),
        )


@dataclass
class _ExportState:
    """Most recent OTLP export outcome for one signal.

    ``ok`` is ``None`` until the first export is attempted, then ``True`` /
    ``False`` for the latest attempt. ``at`` is its wall-clock time.
    """

    ok: bool | None = None
    at: float | None = None


class _ResultRecordingExporter:
    """Wrap an OTLP exporter to record the outcome of every export.

    The SDK's batch/periodic processors call ``export`` on their own schedule;
    we intercept the return value (and any exception) so ``/healthz`` can report
    whether real telemetry is currently reaching the collector — the probe
    itself never sends anything. All other attributes (``shutdown``,
    ``force_flush``, the metric exporter's ``_preferred_*`` knobs the reader
    reads at construction) delegate transparently to the wrapped exporter.
    """

    def __init__(self, signal: str, exporter: Any) -> None:
        self._signal = signal
        self._exporter = exporter

    def export(self, *args: Any, **kwargs: Any) -> Any:
        """Delegate the export, recording success/failure either way."""
        success = False
        try:
            result = self._exporter.export(*args, **kwargs)
            success = getattr(result, "name", None) == "SUCCESS"
            return result
        finally:
            _record_export_result(self._signal, success)

    def __getattr__(self, name: str) -> Any:
        # Reached only for attributes not set on the wrapper itself; guard the
        # backing field to avoid recursion before __init__ assigns it.
        if name == "_exporter":
            raise AttributeError(name)
        return getattr(self._exporter, name)


def _wrap_exporter[E](signal: str, exporter: E) -> E:
    """
    Register *signal* as OTLP-configured and wrap its exporter.

    The wrapper delegates everything to *exporter*, so callers keep using it
    as the exporter type the SDK processors expect.
    """
    _export_state[signal] = _ExportState()
    return cast(E, _ResultRecordingExporter(signal, exporter))


def _record_export_result(signal: str, success: bool) -> None:
    """Record the outcome of one real export (defensive; never raises)."""
    state = _export_state.get(signal)
    if state is None:
        return
    state.ok = success
    state.at = time.time()


def export_health() -> list[dict[str, Any]]:
    """Return passive OTLP export health, one entry per configured signal.

    Each entry is ``{"signal": str, "ok": bool | None, "age_seconds": float |
    None}``; ``ok is None`` means no export has happened yet. Returns an empty
    list when no OTLP exporter is configured. Consumed by ``app.health``.
    """
    now = time.time()
    return [
        {
            "signal": signal,
            "ok": state.ok,
            "age_seconds": (
                None if state.at is None else max(0.0, now - state.at)
            ),
        }
        for signal, state in _export_state.items()
    ]


def _build_meter_provider(settings: Any) -> Any:
    """Return a ``MeterProvider`` with the configured readers, or ``None``."""
    global _prometheus_enabled
    readers: list[Any] = []
    if getattr(settings, "metrics_prometheus_enabled", False):
        try:
            from opentelemetry.exporter.prometheus import (
                PrometheusMetricReader,
            )

            readers.append(PrometheusMetricReader())
            _prometheus_enabled = True
        except Exception:  # noqa: BLE001 - missing exporter degrades
            logger.warning(
                "Prometheus exporter unavailable; /metrics will not serve."
            )
    if _otlp_metrics_configured():
        try:
            from opentelemetry.exporter.otlp.proto.http.metric_exporter import (  # noqa: E501
                OTLPMetricExporter,
            )
            from opentelemetry.sdk.metrics.export import (
                PeriodicExportingMetricReader,
            )

            exporter = _wrap_exporter("metrics", OTLPMetricExporter())
            readers.append(PeriodicExportingMetricReader(exporter))
            logger.info(
                "OTLP metrics exporter configured, endpoint: %s",
                _effective_endpoint("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT"),
            )
        except Exception:  # noqa: BLE001
            logger.warning("OTLP metric exporter setup failed", exc_info=True)
    if not readers:
        return None
    return MeterProvider(resource=_resource(), metric_readers=readers)


def _build_tracer_provider(settings: Any) -> Any:
    """Return a ``TracerProvider`` exporting via OTLP, or ``None``."""
    if not _otlp_traces_configured():
        return None
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )

        provider = TracerProvider(resource=_resource())
        provider.add_span_processor(
            BatchSpanProcessor(_wrap_exporter("traces", OTLPSpanExporter()))
        )
        logger.info(
            "OTLP traces exporter configured, endpoint: %s",
            _effective_endpoint("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"),
        )
        return provider
    except Exception:  # noqa: BLE001
        logger.warning("OTLP span exporter setup failed", exc_info=True)
        return None


def _build_logger_provider(settings: Any) -> Any:
    """Return a ``LoggerProvider`` exporting via OTLP, or ``None``."""
    if not _otlp_logs_configured():
        return None
    try:
        from opentelemetry.exporter.otlp.proto.http._log_exporter import (
            OTLPLogExporter,
        )

        provider = LoggerProvider(resource=_resource())
        provider.add_log_record_processor(
            BatchLogRecordProcessor(_wrap_exporter("logs", OTLPLogExporter()))
        )
        logger.info(
            "OTLP logs exporter configured, endpoint: %s",
            _effective_endpoint("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT"),
        )
        return provider
    except Exception:  # noqa: BLE001
        logger.warning("OTLP log exporter setup failed", exc_info=True)
        return None


def _build_logging_handler(logger_provider: Any) -> Any:
    """Return a stdlib-logging -> OTLP handler, or ``None`` if unavailable.

    Prefers the handler from ``opentelemetry-instrumentation-logging``; the
    SDK's own ``LoggingHandler`` is deprecated as of opentelemetry-sdk 1.43.
    Falls back to the SDK handler (deprecation warning suppressed) when the
    instrumentation package is not installed, so a slim deployment that only
    has ``opentelemetry-sdk`` still exports its logs rather than silently
    dropping them.
    """
    try:
        from opentelemetry.instrumentation.logging.handler import (
            LoggingHandler,
        )

        return LoggingHandler(logger_provider=logger_provider)
    except ImportError:
        pass
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            from opentelemetry.sdk._logs import LoggingHandler as _SdkHandler

            return _SdkHandler(logger_provider=logger_provider)
    except Exception:  # noqa: BLE001
        logger.warning("OTLP logging handler unavailable", exc_info=True)
        return None


def _resource() -> Any:
    """Build the OTEL resource (``service.name`` / ``service.version``)."""
    from opentelemetry.sdk.resources import OTELResourceDetector, Resource

    # Attributes passed to Resource.create win over OTEL_SERVICE_NAME and
    # OTEL_RESOURCE_ATTRIBUTES, so apply the environment on top of the defaults.
    # service.version comes from the shared resolver (env override → package
    # metadata) so it matches the X-Quartermaster-Version header and the SPA.
    return Resource.create(
        {
            "service.name": "quartermaster",
            "service.version": app_version(),
            **OTELResourceDetector().detect().attributes,
        }
    )


def _effective_endpoint(signal_var: str) -> str:
    """Return the endpoint that the OTEL SDK will use for a given signal.

    The SDK prefers the signal-specific var over the generic base endpoint.
    Falls back to the SDK's compiled-in default when neither is set (which
    only happens when Prometheus-only metrics are active).
    """
    return (
        os.environ.get(signal_var)
        or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        or "http://localhost:4318 (SDK default)"
    )


def _otlp_metrics_configured() -> bool:
    """Return whether an OTLP metrics endpoint is set in the environment."""
    return bool(
        os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        or os.environ.get("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT")
    )


def _otlp_traces_configured() -> bool:
    """Return whether an OTLP traces endpoint is set in the environment."""
    return bool(
        os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        or os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    )


def _otlp_logs_configured() -> bool:
    """Return whether an OTLP logs endpoint is set in the environment."""
    return bool(
        os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        or os.environ.get("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT")
    )


def _create_instruments(meter: Any) -> None:
    """Create every instrument, once per distinct meter object."""
    global _instr_meter
    global _tool_calls, _tool_duration
    global _resolve_calls, _resolve_candidates, _resolve_kits
    global _resolve_response_tokens, _rerank_duration
    global _kit_offers, _kit_fetches, _section_fetches
    global _gap_requested, _gap_detected
    global _kit_followups, _context_domains
    if _instr_meter is meter:
        return
    _instr_meter = meter

    _tool_calls = meter.create_counter(
        "qm.tool.calls", unit="1", description="MCP tool invocations."
    )
    _tool_duration = meter.create_histogram(
        "qm.tool.duration", unit="ms", description="MCP tool call duration."
    )
    _resolve_calls = meter.create_counter(
        "qm.resolve.calls",
        unit="1",
        description=(
            "resolve_kits calls by engine, confidence, pending "
            "clarification and what the context did."
        ),
    )
    _resolve_candidates = meter.create_histogram(
        "qm.resolve.candidates",
        unit="1",
        description="Retrieval candidates per resolve, before the limit cut.",
    )
    _resolve_kits = meter.create_histogram(
        "qm.resolve.kits",
        unit="1",
        description="Kits offered per resolve.",
    )
    _resolve_response_tokens = meter.create_histogram(
        "qm.resolve.response_tokens",
        unit="token",
        description="Tokens of the resolve_kits response.",
    )
    _rerank_duration = meter.create_histogram(
        "qm.rerank.duration",
        unit="ms",
        description="LLM rerank latency by outcome.",
    )
    _kit_offers = meter.create_counter(
        "qm.kit.offers",
        unit="1",
        description="Kits offered by resolve_kits, by kit and rank.",
    )
    _kit_fetches = meter.create_counter(
        "qm.kit.fetches",
        unit="1",
        description=(
            "Kit fetches by kit, channel and the rank the kit was offered at."
        ),
    )
    _kit_followups = meter.create_counter(
        "qm.kit.followups",
        unit="1",
        description=(
            "What became of the offered kits, once per conversation and kit."
        ),
    )
    _context_domains = meter.create_counter(
        "qm.context.domains",
        unit="1",
        description="Domains a context was compared with, by outcome.",
    )
    _section_fetches = meter.create_counter(
        "qm.section.fetches",
        unit="1",
        description="Section fetches by kit, section and channel.",
    )
    _gap_requested = meter.create_counter(
        "qm.gap.requested",
        unit="1",
        description="Kit-gap requests filed by clients.",
    )
    _gap_detected = meter.create_counter(
        "qm.gap.detected",
        unit="1",
        description=(
            "Catalog gaps detected by resolve_kits (catalog-recall miss)."
        ),
    )

    meter.create_observable_gauge(
        "qm.catalog.kits",
        callbacks=[_observe("kits")],
        unit="1",
        description="Kits in the catalog.",
    )
    meter.create_observable_gauge(
        "qm.catalog.sections",
        callbacks=[_observe("sections")],
        unit="1",
        description="Sections in the catalog.",
    )
    meter.create_observable_gauge(
        "qm.catalog.total_tokens",
        callbacks=[_observe("total_tokens")],
        unit="token",
        description="Total kit tokens in the catalog.",
    )
    meter.create_observable_gauge(
        "qm.catalog.always_load_tokens",
        callbacks=[_observe("always_load_tokens")],
        unit="token",
        description="Always-load kit tokens in the catalog.",
    )

    meter.create_observable_gauge(
        "qm.embeddings.ready",
        callbacks=[_embeddings_ready_observer],
        unit="1",
        description=(
            "Whether the background embedding warmup has finished (1) or "
            "resolve_kits still selects by keyword only (0)."
        ),
    )
    meter.create_observable_gauge(
        "qm.embeddings.warmup_docs_total",
        callbacks=[_embeddings_progress_observer("total")],
        unit="1",
        description=(
            "Kit documents to embed in the current/last warmup pass (one "
            "per public kit major)."
        ),
    )
    meter.create_observable_gauge(
        "qm.embeddings.warmup_docs_done",
        callbacks=[_embeddings_progress_observer("done")],
        unit="1",
        description=(
            "Kit documents embedded so far in the current/last warmup pass."
        ),
    )
    meter.create_observable_gauge(
        "qm.embeddings.warmup_thread_niceness",
        callbacks=[_embeddings_niceness_observer],
        unit="1",
        description=(
            "The embedding warmup thread's OS niceness, read back live "
            "(absent before warmup starts or when unsupported)."
        ),
    )


# ---------------------------------------------------------------------------
# Catalog stats (observable-gauge backing)
# ---------------------------------------------------------------------------


@dataclass
class _CatalogStats:
    """Catalog aggregates."""

    kits: int = 0
    sections: int = 0
    total_tokens: int = 0
    always_load_tokens: int = 0


def _observe(field: str) -> Any:
    """Return an observable-gauge callback yielding the catalog's *field*."""

    def _callback(_options: Any) -> list[Any]:
        try:
            return [Observation(getattr(_catalog_stats(), field), {})]
        except Exception:  # noqa: BLE001 - a scrape must never raise
            logger.debug("catalog gauge %r failed", field, exc_info=True)
            return []

    return _callback


def _embeddings_ready_observer(_options: Any) -> list[Any]:
    """Observable-gauge callback: 1 once the background warmup is ready."""
    try:
        # Local import: app.embeddings -> app.resolver -> app.telemetry is
        # already a cycle, so this module cannot import app.embeddings at
        # load time.
        from app.embeddings import is_ready

        return [Observation(1 if is_ready() else 0, {})]
    except Exception:  # noqa: BLE001 - a scrape must never raise
        logger.debug("embeddings ready gauge failed", exc_info=True)
        return []


def _embeddings_progress_observer(field: str) -> Any:
    """Return an observable-gauge callback yielding warmup docs done/total."""

    def _callback(_options: Any) -> list[Any]:
        try:
            from app.embeddings import warmup_progress

            done, total = warmup_progress()
            value = done if field == "done" else total
            return [Observation(value, {})]
        except Exception:  # noqa: BLE001 - a scrape must never raise
            logger.debug(
                "embeddings progress gauge %r failed", field, exc_info=True
            )
            return []

    return _callback


def _embeddings_niceness_observer(_options: Any) -> list[Any]:
    """Observable-gauge callback: the warmup thread's live OS niceness."""
    try:
        from app.embeddings import warmup_thread_niceness

        niceness = warmup_thread_niceness()
        if niceness is None:
            return []
        return [Observation(niceness, {})]
    except Exception:  # noqa: BLE001 - a scrape must never raise
        logger.debug("embeddings niceness gauge failed", exc_info=True)
        return []


def _catalog_fingerprint() -> str:
    """Return a hash of the company-wide kits' manifests and outlines.

    Editing any manifest or section (title, gloss or size) changes it, so it
    keys the catalog-stats cache.
    """
    from dataclasses import asdict

    from app.kits import iter_catalog, read_kit_outline

    parts: list[str] = []
    for info, app in iter_catalog():
        manifest = asdict(app)
        manifest["__name__"] = info.name
        manifest["__latest__"] = info.latest_version
        parts.append(json.dumps(manifest, sort_keys=True))
        outline = read_kit_outline(info.name, subject=None)
        parts.append(json.dumps(outline, sort_keys=True))
    blob = "\n".join(parts)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _catalog_stats() -> _CatalogStats:
    """Return the catalog stats, cached by catalog fingerprint."""
    global _stats_cache

    try:
        fingerprint = _catalog_fingerprint()
    except Exception:  # noqa: BLE001
        fingerprint = ""
    if (
        _stats_cache is not None
        and fingerprint
        and _stats_cache[0] == fingerprint
    ):
        return _stats_cache[1]
    stats = _compute_catalog_stats()
    if fingerprint:
        _stats_cache = (fingerprint, stats)
    return stats


def _compute_catalog_stats() -> _CatalogStats:
    """Walk the company-wide kits and tally kit/section/token counts."""
    from app.kits import iter_catalog, read_kit, read_kit_outline

    stats = _CatalogStats()
    for info, _applicability in iter_catalog():
        stats.kits += 1
        outline = read_kit_outline(info.name, subject=None)
        version = outline["version"]
        for section in outline["sections"]:
            try:
                body = read_kit(
                    info.name, version, [section["id"]], subject=None
                )
                toks = count_tokens(body)
            except Exception:  # noqa: BLE001 - estimate if a body won't read
                toks = estimate_tokens_from_bytes(section["bytes"])
            stats.sections += 1
            stats.total_tokens += toks
            if section["always_load"]:
                stats.always_load_tokens += toks
    return stats


# ---------------------------------------------------------------------------
# Recording helpers (all defensive — never raise into the request path)
# ---------------------------------------------------------------------------


def is_enabled() -> bool:
    """Return whether anything recorded here can be exported."""
    return _initialized


def record_tool_call(tool: str | None, ok: bool, duration_ms: float) -> None:
    """Record one MCP tool invocation (count + duration)."""
    if not _initialized:
        return
    try:
        attrs = {"tool": tool or "unknown", "ok": ok}
        _tool_calls.add(1, attrs)
        _tool_duration.record(duration_ms, attrs)
    except Exception:  # noqa: BLE001
        logger.debug("record_tool_call failed", exc_info=True)


def record_resolve(
    *,
    engine: str,
    confidence: str,
    needs_clarification: bool,
    candidates: int,
    offers: list[tuple[str, str]],
    response_tokens: int,
    rerank: dict[str, Any] | None,
    context: dict[str, str | bool],
) -> None:
    """
    Record one ``resolve_kits`` response (no task or context text).

    :param engine: The selection engine that ran.
    :param confidence: How well the best kit matches (``low`` is a weak
        match).
    :param needs_clarification: Whether the response asks for clarification.
    :param candidates: Retrieval candidates before the limit cut.
    :param offers: ``(kit, rank)`` per offered kit; *rank* is the 1-based
        position, or ``always`` for an appended mandatory kit.
    :param response_tokens: Tokens of the response.
    :param rerank: ``{ms, outcome}`` when an LLM reranked, else ``None``.
    :param context: The labels about the context: ``context_source``,
        ``context_filter`` and ``asked_again``.
    """
    if not _initialized:
        return
    try:
        _resolve_calls.add(
            1,
            {
                "engine": engine,
                "confidence": confidence,
                "needs_clarification": needs_clarification,
                **context,
            },
        )
        _resolve_candidates.record(candidates)
        _resolve_kits.record(len(offers))
        _resolve_response_tokens.record(response_tokens)
        if rerank is not None:
            _rerank_duration.record(
                rerank["ms"], {"outcome": rerank["outcome"]}
            )
        for kit, rank in offers:
            _kit_offers.add(1, {"kit": kit, "rank": rank})
    except Exception:  # noqa: BLE001
        logger.debug("record_resolve failed", exc_info=True)


def record_fetch(
    *, kit: str, via: str, offered_rank: str, section_ids: list[str]
) -> None:
    """
    Record one fetch of kit content.

    :param kit: Kit name.
    :param via: ``get_kit``, ``resources/read`` or ``skills/get``.
    :param offered_rank: The rank the kit was offered at (``1``…, or
        ``always``), ``none`` when the caller's recent resolves did not offer
        it, ``unlinked`` when the caller cannot be told apart.
    :param section_ids: Sections fetched (only emitted when section-level
        metrics are enabled).
    """
    if not _initialized:
        return
    try:
        _kit_fetches.add(
            1, {"kit": kit, "via": via, "offered_rank": offered_rank}
        )
        if _section_level:
            for section_id in section_ids:
                _section_fetches.add(
                    1, {"kit": kit, "section_id": section_id, "via": via}
                )
    except Exception:  # noqa: BLE001
        logger.debug("record_fetch failed", exc_info=True)


def record_followup(kind: str, event: str) -> None:
    """
    Record what became of a kit in a conversation (:mod:`app.followups`).

    :param kind: ``mandatory``, ``matching`` or ``unsure``.
    :param event: ``sent`` or ``listed`` when the conversation is first offered
        the kit; for a listed one later ``opened``, ``maybe_opened`` or
        ``sent_later``.
    """
    if not _initialized:
        return
    try:
        _kit_followups.add(1, {"kind": kind, "event": event})
    except Exception:  # noqa: BLE001
        logger.debug("record_followup failed", exc_info=True)


def record_context_domain(domain: str, outcome: str) -> None:
    """Record that a context ``fits`` a *domain*, is ``unclear`` about it or
    ``left_out`` its kits."""
    if not _initialized:
        return
    try:
        _context_domains.add(1, {"domain": domain, "outcome": outcome})
    except Exception:  # noqa: BLE001
        logger.debug("record_context_domain failed", exc_info=True)


def record_gap_request() -> None:
    """Record that a client filed a kit-gap request."""
    if not _initialized:
        return
    try:
        _gap_requested.add(1)
    except Exception:  # noqa: BLE001
        logger.debug("record_gap_request failed", exc_info=True)


def record_gap_detected() -> None:
    """Record that ``resolve_kits`` detected a catalog gap.

    Distinct from :func:`record_gap_request`, which counts actual issue
    filings: this counts every catalog-recall miss, whether or not the
    agent goes on to file it.
    """
    if not _initialized:
        return
    try:
        _gap_detected.add(1)
    except Exception:  # noqa: BLE001
        logger.debug("record_gap_detected failed", exc_info=True)


# ---------------------------------------------------------------------------
# Tracing helpers
# ---------------------------------------------------------------------------


class _NullSpan:
    """A no-op span used when tracing is unavailable."""

    def set_attribute(self, *_args: Any, **_kwargs: Any) -> None:
        """Ignore attribute writes."""
        return None


def set_attrs(span: Any, attributes: dict[str, Any] | None) -> None:
    """Set span attributes defensively (skips ``None`` values)."""
    if span is None or not attributes:
        return
    try:
        for key, value in attributes.items():
            if value is None:
                continue
            span.set_attribute(key, value)
    except Exception:  # noqa: BLE001
        logger.debug("set_attrs failed", exc_info=True)


@contextlib.contextmanager
def span(name: str, attributes: dict[str, Any] | None = None) -> Iterator[Any]:
    """
    Start a span as the current span, yielding it (or a no-op span).

    Always safe: when tracing is unconfigured or OpenTelemetry is absent it
    yields a :class:`_NullSpan` whose ``set_attribute`` is a no-op.

    :param name: Span name.
    :param attributes: Optional initial attributes.
    :yields: The active span (or a no-op span).
    """
    tracer = _tracer
    if tracer is None or not _OTEL_AVAILABLE:
        yield _NullSpan()
        return
    try:
        manager = tracer.start_as_current_span(name)
    except Exception:  # noqa: BLE001
        yield _NullSpan()
        return
    with manager as active:
        set_attrs(active, attributes)
        yield active


# ---------------------------------------------------------------------------
# Prometheus pull endpoint support
# ---------------------------------------------------------------------------


def prometheus_enabled() -> bool:
    """Return whether a Prometheus reader was installed (so ``/metrics``
    can serve)."""
    return _prometheus_enabled


def prometheus_exposition() -> tuple[bytes, str]:
    """Return the Prometheus exposition payload and its content type."""
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

    return generate_latest(), CONTENT_TYPE_LATEST


def reset_for_test() -> None:
    """Clear cached catalog state and force instrument rebuild.

    Test-only helper so a fresh injected provider rebuilds instruments and
    stale per-fixture catalog caches do not leak across tests.
    """
    global _stats_cache, _instr_meter
    _stats_cache = None
    _instr_meter = None
    _export_state.clear()
