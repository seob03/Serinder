"""Phoenix tracing stays optional, private by default, and evaluation-scoped."""
from contextlib import nullcontext
import builtins
import os
from pathlib import Path
import sys
from types import ModuleType

import pytest

import serinder_agent.observability as observability
from serinder_agent.observability import (
    agent_query_span,
    evaluation_case_span,
    phoenix_tracing,
    record_agent_response,
    record_v4_interpretation,
    record_evaluation_result,
    setup_phoenix_from_env,
)


_PRODUCTION_PHOENIX_ENV_FILE = observability._PHOENIX_ENV_FILE


@pytest.fixture(autouse=True)
def isolate_phoenix_env_file(monkeypatch, tmp_path):
    """Keep developer-local Phoenix credentials out of the test process."""
    env_keys = (
        "SERINDER_PHOENIX_ENABLED",
        "SERINDER_PHOENIX_CAPTURE_CONTENT",
        "PHOENIX_PROJECT_NAME",
        "PHOENIX_COLLECTOR_ENDPOINT",
        "PHOENIX_API_KEY",
    )
    originally_missing = {key for key in env_keys if key not in os.environ}
    for key in env_keys:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(
        observability,
        "_PHOENIX_ENV_FILE",
        tmp_path / ".env.phoenix",
        raising=False,
    )
    yield
    for key in originally_missing:
        os.environ.pop(key, None)


class FakeSpan:
    def __init__(self):
        self.attributes = {}

    def set_attribute(self, key, value):
        self.attributes[key] = value


class FakeTracer:
    def __init__(self, span):
        self.span = span

    def start_as_current_span(self, name, *, attributes):
        self.span.name = name
        self.span.attributes.update(attributes)
        return nullcontext(self.span)


class FakeProvider:
    def __init__(self, events=None):
        self.span = FakeSpan()
        self.events = events if events is not None else []

    def get_tracer(self, name):
        self.tracer_name = name
        return FakeTracer(self.span)

    def force_flush(self):
        self.events.append(("force_flush", self))

    def shutdown(self):
        self.events.append(("shutdown", self))


def install_fake_phoenix(monkeypatch):
    state = {
        "events": [],
        "instrumentors": [],
        "metadata": [],
        "providers": [],
        "register_calls": [],
        "sessions": [],
    }
    package = ModuleType("phoenix")
    package.__path__ = []
    otel = ModuleType("phoenix.otel")
    openinference = ModuleType("openinference")
    openinference.__path__ = []
    instrumentation = ModuleType("openinference.instrumentation")
    instrumentation.__path__ = []
    langchain = ModuleType("openinference.instrumentation.langchain")

    def register(**kwargs):
        provider = FakeProvider(state["events"])
        state["register_calls"].append(kwargs)
        state["providers"].append(provider)
        return provider

    def using_metadata(value):
        state["metadata"].append(value)
        return nullcontext()

    def using_session(value=None, *, session_id=None):
        state["sessions"].append(session_id or value)
        return nullcontext()

    class TraceConfig:
        def __init__(self, **kwargs):
            vars(self).update(kwargs)

    class LangChainInstrumentor:
        def __init__(self):
            state["instrumentors"].append(self)

        def instrument(self, **kwargs):
            self.instrument_kwargs = kwargs
            state["events"].append(("instrument", kwargs["tracer_provider"]))

        def uninstrument(self):
            state["events"].append(
                ("uninstrument", self.instrument_kwargs["tracer_provider"])
            )

    class SpanAttributes:
        OPENINFERENCE_SPAN_KIND = "openinference.span.kind"

    class ChainValue:
        value = "CHAIN"

    class AgentValue:
        value = "AGENT"

    class OpenInferenceSpanKindValues:
        CHAIN = ChainValue()
        AGENT = AgentValue()

    otel.register = register
    otel.using_metadata = using_metadata
    otel.using_session = using_session
    otel.SpanAttributes = SpanAttributes
    otel.OpenInferenceSpanKindValues = OpenInferenceSpanKindValues
    instrumentation.TraceConfig = TraceConfig
    langchain.LangChainInstrumentor = LangChainInstrumentor
    monkeypatch.setitem(sys.modules, "phoenix", package)
    monkeypatch.setitem(sys.modules, "phoenix.otel", otel)
    monkeypatch.setitem(sys.modules, "openinference", openinference)
    monkeypatch.setitem(sys.modules, "openinference.instrumentation", instrumentation)
    monkeypatch.setitem(
        sys.modules,
        "openinference.instrumentation.langchain",
        langchain,
    )
    return state


def test_setup_loads_project_credentials_from_agent_phoenix_env(monkeypatch):
    state = install_fake_phoenix(monkeypatch)
    env_file = Path(observability._PHOENIX_ENV_FILE)
    env_file.write_text(
        "SERINDER_PHOENIX_ENABLED=1\n"
        "PHOENIX_PROJECT_NAME=serinder-test\n"
        "PHOENIX_COLLECTOR_ENDPOINT=https://phoenix.example/v1/traces\n"
        "PHOENIX_API_KEY=secret-from-file\n",
        encoding="utf-8",
    )
    for key in (
        "SERINDER_PHOENIX_ENABLED",
        "PHOENIX_PROJECT_NAME",
        "PHOENIX_COLLECTOR_ENDPOINT",
        "PHOENIX_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    setup_phoenix_from_env()

    assert state["register_calls"][0]["project_name"] == "serinder-test"
    assert state["register_calls"][0]["endpoint"] == (
        "https://phoenix.example/v1/traces"
    )
    assert os.environ["PHOENIX_API_KEY"] == "secret-from-file"


def test_process_environment_overrides_agent_phoenix_env(monkeypatch):
    state = install_fake_phoenix(monkeypatch)
    env_file = Path(observability._PHOENIX_ENV_FILE)
    env_file.write_text(
        "SERINDER_PHOENIX_ENABLED=0\n"
        "PHOENIX_PROJECT_NAME=file-project\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("SERINDER_PHOENIX_ENABLED", "1")
    monkeypatch.setenv("PHOENIX_PROJECT_NAME", "process-project")

    setup_phoenix_from_env()

    assert state["register_calls"][0]["project_name"] == "process-project"


def test_phoenix_env_path_is_stable_across_working_directories(
    monkeypatch,
    tmp_path,
):
    calls = []
    monkeypatch.setattr(
        observability,
        "_PHOENIX_ENV_FILE",
        _PRODUCTION_PHOENIX_ENV_FILE,
    )
    monkeypatch.setattr(
        observability,
        "load_dotenv",
        lambda path, *, override: calls.append((path, override)),
    )
    monkeypatch.chdir(tmp_path)

    observability._load_phoenix_env()

    assert calls == [(
        Path(observability.__file__).resolve().parents[2] / ".env.phoenix",
        False,
    )]


def test_disabled_setup_does_not_import_optional_dependency(monkeypatch):
    monkeypatch.delenv("SERINDER_PHOENIX_ENABLED", raising=False)
    imported = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.startswith(("phoenix", "openinference")):
            raise AssertionError("disabled tracing must not import optional dependencies")
        return imported(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    assert setup_phoenix_from_env() is None


def test_enabled_setup_registers_http_export_and_masks_content_by_default(monkeypatch):
    state = install_fake_phoenix(monkeypatch)
    monkeypatch.setenv("SERINDER_PHOENIX_ENABLED", "true")
    monkeypatch.setenv("PHOENIX_PROJECT_NAME", "serinder-v3-DC01")
    monkeypatch.setenv("PHOENIX_COLLECTOR_ENDPOINT", "http://127.0.0.1:6006/v1/traces")
    for key in (
        "OPENINFERENCE_HIDE_INPUTS",
        "OPENINFERENCE_HIDE_OUTPUTS",
        "OPENINFERENCE_HIDE_INPUT_IMAGES",
        "OPENINFERENCE_HIDE_EMBEDDINGS_VECTORS",
        "OPENINFERENCE_HIDE_PROMPTS",
    ):
        monkeypatch.setenv(key, "false")

    provider = setup_phoenix_from_env()

    assert provider is state["providers"][0]
    assert len(state["register_calls"]) == 1
    call = state["register_calls"][0]
    config = call.pop("config")
    assert call == {
        "project_name": "serinder-v3-DC01",
        "endpoint": "http://127.0.0.1:6006/v1/traces",
        "protocol": "http/protobuf",
        "auto_instrument": False,
        "batch": True,
        "set_global_tracer_provider": False,
    }
    assert config.hide_inputs is True
    assert config.hide_outputs is True
    assert config.hide_input_images is True
    assert config.hide_embeddings_vectors is True
    assert config.hide_prompts is True


def test_explicit_content_capture_disables_private_defaults(monkeypatch):
    state = install_fake_phoenix(monkeypatch)
    monkeypatch.setenv("SERINDER_PHOENIX_ENABLED", "1")
    monkeypatch.setenv("SERINDER_PHOENIX_CAPTURE_CONTENT", "1")
    monkeypatch.setenv("OPENINFERENCE_HIDE_INPUTS", "true")

    setup_phoenix_from_env()

    config = state["register_calls"][0]["config"]
    assert config.hide_inputs is False
    assert config.hide_outputs is False
    assert config.hide_input_images is False
    assert config.hide_embeddings_vectors is False
    assert config.hide_prompts is False
    assert os.environ["OPENINFERENCE_HIDE_INPUTS"] == "true"


def test_enabled_setup_explains_missing_optional_dependency(monkeypatch):
    monkeypatch.setenv("SERINDER_PHOENIX_ENABLED", "1")
    imported = builtins.__import__

    def missing_phoenix(name, *args, **kwargs):
        if name.startswith(("phoenix", "openinference")):
            raise ModuleNotFoundError(f"No module named '{name}'")
        return imported(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "phoenix", raising=False)
    monkeypatch.delitem(sys.modules, "phoenix.otel", raising=False)
    monkeypatch.setattr(builtins, "__import__", missing_phoenix)

    with pytest.raises(RuntimeError, match=r"\[observability\]"):
        setup_phoenix_from_env()


def test_phoenix_tracing_owns_instrumentation_and_provider_for_each_suite(monkeypatch):
    state = install_fake_phoenix(monkeypatch)
    monkeypatch.setenv("SERINDER_PHOENIX_ENABLED", "1")

    active_providers = []
    with phoenix_tracing() as active:
        active_providers.append(active)
    with pytest.raises(ValueError):
        with phoenix_tracing() as active:
            active_providers.append(active)
            raise ValueError("stop")

    first, second = active_providers
    assert first is not second
    assert state["events"] == [
        ("instrument", first),
        ("uninstrument", first),
        ("force_flush", first),
        ("shutdown", first),
        ("instrument", second),
        ("uninstrument", second),
        ("force_flush", second),
        ("shutdown", second),
    ]
    assert len(state["instrumentors"]) == 2
    for instrumentor, provider in zip(state["instrumentors"], active_providers):
        assert instrumentor.instrument_kwargs["tracer_provider"] is provider
        config = instrumentor.instrument_kwargs["config"]
        assert config.hide_inputs is True
        assert config.hide_outputs is True


def test_phoenix_tracing_groups_cases_under_one_generated_run(monkeypatch):
    state = install_fake_phoenix(monkeypatch)
    monkeypatch.setenv("SERINDER_PHOENIX_ENABLED", "1")

    with phoenix_tracing() as provider:
        with evaluation_case_span(
            provider,
            case_id="DC01",
            version="v3",
            repeat=1,
        ):
            pass
        with evaluation_case_span(
            provider,
            case_id="DC02",
            version="v3",
            repeat=1,
        ):
            pass

    run_ids = [metadata["evaluation_run_id"] for metadata in state["metadata"]]
    assert len(set(run_ids)) == 1
    assert run_ids[0]
    assert state["sessions"] == [run_ids[0], run_ids[0]]


def test_separate_phoenix_suites_use_distinct_run_ids(monkeypatch):
    state = install_fake_phoenix(monkeypatch)
    monkeypatch.setenv("SERINDER_PHOENIX_ENABLED", "1")
    run_ids = iter(("suite-a", "suite-b"))
    monkeypatch.setattr(observability, "_new_evaluation_run_id", lambda: next(run_ids))

    for case_id in ("DC01", "DC02"):
        with phoenix_tracing() as provider:
            with evaluation_case_span(
                provider,
                case_id=case_id,
                version="v3",
                repeat=1,
            ):
                pass

    assert state["sessions"] == ["suite-a", "suite-b"]
    assert [item["evaluation_run_id"] for item in state["metadata"]] == [
        "suite-a",
        "suite-b",
    ]


@pytest.mark.parametrize("failure_stage", ("force_flush", "shutdown"))
def test_phoenix_tracing_clears_run_id_after_exporter_failure(
    monkeypatch,
    failure_stage,
):
    state = install_fake_phoenix(monkeypatch)
    monkeypatch.setenv("SERINDER_PHOENIX_ENABLED", "1")

    def fail_export():
        raise RuntimeError(failure_stage)

    with pytest.raises(RuntimeError, match=failure_stage):
        with phoenix_tracing() as provider:
            setattr(provider, failure_stage, fail_export)

    with evaluation_case_span(
        FakeProvider(),
        case_id="after-failure",
        version="v3",
        repeat=1,
    ):
        pass

    assert "evaluation_run_id" not in state["metadata"][-1]
    assert state["sessions"] == []
    if failure_stage == "force_flush":
        assert any(event[0] == "shutdown" for event in state["events"])


def test_phoenix_tracing_is_a_noop_when_disabled(monkeypatch):
    monkeypatch.delenv("SERINDER_PHOENIX_ENABLED", raising=False)
    imported = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.startswith(("phoenix", "openinference")):
            raise AssertionError("disabled tracing must not import optional dependencies")
        return imported(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    with phoenix_tracing() as provider:
        assert provider is None


def test_case_span_tags_safe_identity_and_records_outcome(monkeypatch):
    state = install_fake_phoenix(monkeypatch)
    provider = FakeProvider()

    with evaluation_case_span(
        provider,
        case_id="DC01",
        version="v3",
        repeat=2,
        category="read",
    ) as span:
        record_evaluation_result(span, {
            "runnerError": "case_timeout",
            "score": {"passed": False, "verdict": "fail", "failures": ["missing_evidence"]},
            "milestones": {"typedPlanObserved": True, "compileObserved": False},
            "cost": {"modelCalls": 4},
        })

    assert state["metadata"] == [{
        "case_id": "DC01",
        "version": "v3",
        "repeat": 2,
        "category": "read",
    }]
    assert provider.span.name == "serinder.evaluation.case"
    assert provider.span.attributes == {
        "openinference.span.kind": "CHAIN",
        "serinder.evaluation.case_id": "DC01",
        "serinder.evaluation.version": "v3",
        "serinder.evaluation.repeat": 2,
        "serinder.evaluation.category": "read",
        "serinder.evaluation.passed": False,
        "serinder.evaluation.verdict": "fail",
        "serinder.evaluation.runner_error": "case_timeout",
        "serinder.evaluation.failure_count": 1,
        "serinder.evaluation.failure_codes": ["missing_evidence"],
        "serinder.evaluation.unverifiable_count": 0,
        "serinder.evaluation.unverifiable_codes": [],
        "serinder.evaluation.typed_plan_observed": True,
        "serinder.evaluation.compile_observed": False,
        "serinder.evaluation.model_calls": 4,
    }


def test_result_records_unverifiable_diagnostics_separately_from_failures():
    span = FakeSpan()

    record_evaluation_result(span, {
        "score": {
            "passed": False,
            "verdict": "unverifiable",
            "failures": [],
            "unverifiable": [
                "manual_review:comparison",
                "scorer_error:TypeError",
            ],
        },
    })

    assert span.attributes["serinder.evaluation.failure_count"] == 0
    assert span.attributes["serinder.evaluation.failure_codes"] == []
    assert span.attributes["serinder.evaluation.unverifiable_count"] == 2
    assert span.attributes["serinder.evaluation.unverifiable_codes"] == [
        "manual_review",
        "scorer_error",
    ]


def test_case_span_is_a_noop_when_tracing_is_disabled():
    with evaluation_case_span(None, case_id="DC01", version="v3", repeat=1) as span:
        assert span is None
        record_evaluation_result(span, {"score": {"passed": False}})


def test_agent_query_span_groups_manual_comparisons_without_prompt_content(monkeypatch):
    state = install_fake_phoenix(monkeypatch)
    provider = FakeProvider()

    with agent_query_span(
        provider,
        thread_id="thread-v3",
        engine="v3",
        comparison_id="comparison-1",
    ) as span:
        record_agent_response(span, status="completed", intent="planner_list")

    assert state["sessions"] == ["thread-v3"]
    assert state["metadata"] == [{
        "graph.version": "v3",
        "comparison.id": "comparison-1",
    }]
    assert provider.tracer_name == "serinder_agent.query"
    assert provider.span.name == "serinder.agent.query"
    assert provider.span.attributes == {
        "openinference.span.kind": "AGENT",
        "serinder.graph.version": "v3",
        "serinder.comparison.id": "comparison-1",
        "serinder.agent.status": "completed",
        "serinder.agent.intent": "planner_list",
    }


def test_v4_interpretation_span_records_safe_routing_and_cost_fields():
    span = FakeSpan()
    record_v4_interpretation(
        span, parser_version="atomic-v1", status="resolved", operation_kinds=["set_schedule"],
        routing_reason="dispatch_single", retry_count=1, input_tokens=123,
        output_tokens=45, cache_tokens=10, latency_ms=321.5,
    )
    assert span.attributes == {
        "serinder.parser.version": "atomic-v1",
        "serinder.interpretation.status": "resolved",
        "serinder.interpretation.operation_count": 1,
        "serinder.interpretation.operation_kinds": ["set_schedule"],
        "serinder.routing.reason": "dispatch_single",
        "serinder.interpretation.retry_count": 1,
        "serinder.interpretation.input_tokens": 123,
        "serinder.interpretation.output_tokens": 45,
        "serinder.interpretation.cache_tokens": 10,
        "serinder.interpretation.latency_ms": 321.5,
    }
