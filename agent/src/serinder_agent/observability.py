"""Opt-in Phoenix tracing for evaluation runs.

The module intentionally imports Phoenix lazily so the agent and its tests keep
working without the optional observability dependencies.
"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Any, Iterator, Mapping

from dotenv import load_dotenv


_TRUE_VALUES = {"1", "true", "yes", "on"}
_PHOENIX_ENV_FILE = Path(__file__).resolve().parents[2] / ".env.phoenix"
_EVALUATION_RUN_ID: ContextVar[str | None] = ContextVar(
    "serinder_evaluation_run_id",
    default=None,
)
_OPTIONAL_DEPENDENCY_ERROR = (
    "Phoenix tracing requires the optional dependency group; "
    "install the agent with `pip install -e '.[observability]'`."
)


def _is_true(value: str | None) -> bool:
    return str(value or "").strip().lower() in _TRUE_VALUES


def _trace_config_from_env() -> Any:
    from openinference.instrumentation import TraceConfig

    hide_content = not _is_true(os.environ.get("SERINDER_PHOENIX_CAPTURE_CONTENT"))
    return TraceConfig(
        hide_inputs=hide_content,
        hide_outputs=hide_content,
        hide_input_images=hide_content,
        hide_embeddings_vectors=hide_content,
        hide_prompts=hide_content,
    )


def _load_phoenix_env() -> None:
    """Load developer-local tracing settings without overriding deployment env."""
    load_dotenv(_PHOENIX_ENV_FILE, override=False)


def _new_evaluation_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def setup_phoenix_from_env() -> Any | None:
    """Register Phoenix exporters when explicitly enabled.

    Trace content is masked by default. Evaluation runs flush the batch exporter
    explicitly through :func:`phoenix_tracing` before their process can exit.
    """
    _load_phoenix_env()
    env = os.environ
    if not _is_true(env.get("SERINDER_PHOENIX_ENABLED")):
        return None

    try:
        from phoenix.otel import register
        config = _trace_config_from_env()
    except ImportError as exc:
        raise RuntimeError(_OPTIONAL_DEPENDENCY_ERROR) from exc

    return register(
        project_name=env.get("PHOENIX_PROJECT_NAME", "serinder-manual-test"),
        endpoint=env.get(
            "PHOENIX_COLLECTOR_ENDPOINT",
            "http://127.0.0.1:6006/v1/traces",
        ),
        protocol="http/protobuf",
        auto_instrument=False,
        batch=True,
        set_global_tracer_provider=False,
        config=config,
    )


@contextmanager
def phoenix_tracing() -> Iterator[Any | None]:
    """Own, flush, and close optional Phoenix tracing for one evaluation suite."""
    provider = setup_phoenix_from_env()
    if provider is None:
        yield None
        return

    run_id_token = _EVALUATION_RUN_ID.set(_new_evaluation_run_id())
    instrumentor = None
    instrumented = False
    try:
        try:
            from openinference.instrumentation.langchain import LangChainInstrumentor

            config = _trace_config_from_env()
        except ImportError as exc:
            raise RuntimeError(_OPTIONAL_DEPENDENCY_ERROR) from exc

        instrumentor = LangChainInstrumentor()
        instrumentor.instrument(tracer_provider=provider, config=config)
        instrumented = True
        yield provider
    finally:
        try:
            if instrumented and instrumentor is not None:
                instrumentor.uninstrument()
        finally:
            try:
                provider.force_flush()
            finally:
                try:
                    provider.shutdown()
                finally:
                    _EVALUATION_RUN_ID.reset(run_id_token)


@contextmanager
def evaluation_case_span(
    provider: Any | None,
    *,
    case_id: str,
    version: str,
    repeat: int,
    category: str | None = None,
) -> Iterator[Any | None]:
    """Group auto-instrumented graph/model spans under one evaluation case."""
    if provider is None:
        yield None
        return

    from phoenix.otel import (
        OpenInferenceSpanKindValues,
        SpanAttributes,
        using_metadata,
        using_session,
    )

    evaluation_run_id = _EVALUATION_RUN_ID.get()
    metadata: dict[str, str | int] = {
        "case_id": case_id,
        "version": version,
        "repeat": repeat,
    }
    if evaluation_run_id:
        metadata["evaluation_run_id"] = evaluation_run_id
    if category:
        metadata["category"] = category
    attributes = {
        f"serinder.evaluation.{key}": value
        for key, value in metadata.items()
    }
    attributes[SpanAttributes.OPENINFERENCE_SPAN_KIND] = (
        OpenInferenceSpanKindValues.CHAIN.value
    )

    tracer = provider.get_tracer("serinder_agent.evaluation")
    session_context = (
        using_session(session_id=evaluation_run_id)
        if evaluation_run_id
        else nullcontext()
    )
    with session_context:
        with using_metadata(metadata):
            with tracer.start_as_current_span(
                "serinder.evaluation.case",
                attributes=attributes,
            ) as span:
                yield span


@contextmanager
def agent_query_span(
    provider: Any | None,
    *,
    thread_id: str,
    engine: str,
    comparison_id: str | None = None,
) -> Iterator[Any | None]:
    """Group one manual UI request and expose safe comparison filters."""
    if provider is None:
        yield None
        return

    from phoenix.otel import (
        OpenInferenceSpanKindValues,
        SpanAttributes,
        using_metadata,
        using_session,
    )

    metadata = {"graph.version": engine}
    attributes = {
        SpanAttributes.OPENINFERENCE_SPAN_KIND: OpenInferenceSpanKindValues.AGENT.value,
        "serinder.graph.version": engine,
    }
    if comparison_id:
        metadata["comparison.id"] = comparison_id
        attributes["serinder.comparison.id"] = comparison_id

    tracer = provider.get_tracer("serinder_agent.query")
    with using_session(thread_id):
        with using_metadata(metadata):
            with tracer.start_as_current_span(
                "serinder.agent.query",
                attributes=attributes,
            ) as span:
                yield span


def record_agent_response(
    span: Any | None,
    *,
    status: str,
    intent: str,
) -> None:
    """Record non-content outcome fields for a completed manual request."""
    if span is None:
        return
    span.set_attribute("serinder.agent.status", status)
    span.set_attribute("serinder.agent.intent", intent)


def record_v4_interpretation(
    span: Any | None, *, parser_version: str, status: str,
    operation_kinds: list[str], routing_reason: str | None = None,
    retry_count: int | None = None, input_tokens: int | None = None,
    output_tokens: int | None = None, cache_tokens: int | None = None,
    latency_ms: float | None = None,
) -> None:
    """Attach bounded, non-content interpretation diagnostics to a trace span."""
    if span is None:
        return
    values = {
        "serinder.parser.version": parser_version,
        "serinder.interpretation.status": status,
        "serinder.interpretation.operation_count": len(operation_kinds),
        "serinder.interpretation.operation_kinds": operation_kinds,
        "serinder.routing.reason": routing_reason,
        "serinder.interpretation.retry_count": retry_count,
        "serinder.interpretation.input_tokens": input_tokens,
        "serinder.interpretation.output_tokens": output_tokens,
        "serinder.interpretation.cache_tokens": cache_tokens,
        "serinder.interpretation.latency_ms": latency_ms,
    }
    for key, value in values.items():
        if value is not None:
            span.set_attribute(key, value)


def record_evaluation_result(span: Any | None, record: Mapping[str, Any]) -> None:
    """Attach filterable, non-content outcome fields to a case span."""
    if span is None:
        return

    score = record.get("score") or {}
    milestones = record.get("milestones") or {}
    cost = record.get("cost") or {}
    failures = score.get("failures") or []
    unverifiable = score.get("unverifiable") or []
    failure_codes = [str(failure).split(":", 1)[0] for failure in failures]
    unverifiable_codes = [
        str(reason).split(":", 1)[0]
        for reason in unverifiable
    ]

    values = {
        "serinder.evaluation.passed": score.get("passed"),
        "serinder.evaluation.verdict": score.get("verdict"),
        "serinder.evaluation.runner_error": record.get("runnerError"),
        "serinder.evaluation.failure_count": len(failures),
        "serinder.evaluation.failure_codes": failure_codes,
        "serinder.evaluation.unverifiable_count": len(unverifiable),
        "serinder.evaluation.unverifiable_codes": unverifiable_codes,
        "serinder.evaluation.typed_plan_observed": milestones.get("typedPlanObserved"),
        "serinder.evaluation.compile_observed": milestones.get("compileObserved"),
        "serinder.evaluation.model_calls": cost.get("modelCalls"),
    }
    for key, value in values.items():
        if value is not None:
            span.set_attribute(key, value)
