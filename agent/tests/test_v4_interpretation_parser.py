import os

import pytest
import httpx
import openai

from serinder_agent.v4.request_parser import InterpretationError, parse_interpretation


class StubModel:
    def __init__(self, answers, *, configuration_error=False):
        self.answers = list(answers)
        self.calls = 0
        self.configuration_error = configuration_error

    def with_structured_output(self, schema, **kwargs):
        self.schema = schema
        assert kwargs == {"method": "json_schema", "strict": True, "include_raw": True}
        if self.configuration_error:
            raise ValueError("schema rejected")
        return self

    async def ainvoke(self, _messages):
        self.calls += 1
        return self.answers.pop(0)


def _valid():
    return {"raw": None, "parsing_error": None, "parsed": {
        "interpretation": {"status": "resolved", "operations": [{
            "kind": "set_schedule", "inputs": {"target_query": "컴네 복습", "date": "2026-09-24", "start": "10:00"},
        }]},
    }}


def _schema_keywords(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from _schema_keywords(child)
    elif isinstance(value, list):
        for child in value:
            yield from _schema_keywords(child)


def _variant_names(union):
    return [variant["$ref"].rsplit("/", 1)[-1] for variant in union["anyOf"]]


@pytest.mark.asyncio
async def test_parses_schema_checked_result_without_retry():
    model = StubModel([_valid()])
    result = await parse_interpretation("컴네 복습 시간표에 넣어줘", {}, model)
    assert result.operations[0].kind == "set_schedule"
    assert model.calls == 1


@pytest.mark.asyncio
async def test_atomic_parser_submits_openai_supported_strict_schema():
    model = StubModel([_valid()])

    await parse_interpretation("컴네 복습 Todo 만들어줘", {}, model)

    assert model.schema["name"] == "InterpretationOutput"
    assert model.schema["strict"] is True
    assert model.schema["schema"]["type"] == "object"
    keywords = set(_schema_keywords(model.schema["schema"]))
    assert "anyOf" in keywords
    assert "oneOf" not in keywords
    assert "discriminator" not in keywords

    definitions = model.schema["schema"]["$defs"]
    assert _variant_names(definitions["CreateTodoInputs"]["properties"]["timing"]) == [
        "UnscheduledTiming", "DatedTiming", "ScheduledTiming",
    ]
    operation_names = [
        "ListTodosDraft", "ListScheduleDraft", "ListNoticesDraft", "SearchNoticesDraft",
        "CreateTodoDraft", "UpdateTodoDraft", "DeleteTodoDraft",
        "CreateTodosFromNoticesDraft", "SetScheduleDraft", "MoveScheduleDraft",
        "ResizeScheduleDraft", "ClearScheduleDraft",
    ]
    assert _variant_names(
        definitions["ResolvedInterpretation"]["properties"]["operations"]["items"]
    ) == operation_names
    assert _variant_names(
        definitions["PartiallySupportedInterpretation"]["properties"]
        ["supported_operations"]["items"]
    ) == operation_names
    assert _variant_names(model.schema["schema"]["properties"]["interpretation"]) == [
        "ResolvedInterpretation", "ClarificationNeeded", "UnsupportedInterpretation",
        "PartiallySupportedInterpretation",
    ]


@pytest.mark.asyncio
async def test_atomic_parser_reports_retry_tokens_and_latency_without_content():
    class Raw:
        additional_kwargs = {}
        usage_metadata = {"input_tokens": 120, "output_tokens": 30,
                          "input_token_details": {"cache_read": 20}}

    malformed = {"raw": Raw(), "parsed": None, "parsing_error": ValueError("bad")}
    valid = _valid()
    valid["raw"] = Raw()
    model = StubModel([malformed, valid])
    telemetry = {}
    await parse_interpretation("컴네 복습 시간표에 넣어줘", {}, model, telemetry=telemetry)
    assert telemetry["retry_count"] == 1
    assert telemetry["input_tokens"] == 240
    assert telemetry["output_tokens"] == 60
    assert telemetry["cache_tokens"] == 40
    assert telemetry["latency_ms"] >= 0
    assert "컴네 복습" not in str(telemetry)


@pytest.mark.asyncio
async def test_invalid_first_result_retries_once_then_stops():
    invalid = {"raw": None, "parsing_error": ValueError("bad json"), "parsed": None}
    model = StubModel([invalid, _valid()])
    result = await parse_interpretation("컴네 복습 시간표에 넣어줘", {}, model)
    assert result.operations[0].kind == "set_schedule"
    assert model.calls == 2

    model = StubModel([invalid, invalid])
    with pytest.raises(InterpretationError) as exc:
        await parse_interpretation("컴네 복습 시간표에 넣어줘", {}, model)
    assert exc.value.code == "PARSER_OUTPUT_INVALID"
    assert exc.value.retry_count == 1
    assert model.calls == 2


@pytest.mark.asyncio
async def test_schema_error_and_missing_model_do_not_run_business_workflow():
    with pytest.raises(InterpretationError) as exc:
        await parse_interpretation("질문", {}, None)
    assert exc.value.code == "PARSER_UNAVAILABLE"

    model = StubModel([], configuration_error=True)
    with pytest.raises(InterpretationError) as exc:
        await parse_interpretation("질문", {}, model)
    assert exc.value.code == "PARSER_CONFIGURATION_ERROR"
    assert model.calls == 0


@pytest.mark.asyncio
async def test_refusal_is_not_retried_as_invalid_json():
    model = StubModel([{"raw": {"refusal": "cannot answer"}, "parsed": None,
                        "parsing_error": None}])
    with pytest.raises(InterpretationError) as exc:
        await parse_interpretation("질문", {}, model)
    assert exc.value.code == "PARSER_REFUSED"
    assert model.calls == 1


@pytest.mark.asyncio
async def test_provider_timeout_is_distinct_and_never_retried():
    model = StubModel([openai.APITimeoutError(request=httpx.Request("POST", "https://example.invalid"))])

    async def raise_provider_error(_messages):
        model.calls += 1
        raise model.answers[0]

    model.ainvoke = raise_provider_error
    with pytest.raises(InterpretationError) as exc:
        await parse_interpretation("질문", {}, model)
    assert exc.value.code == "PARSER_TIMEOUT"
    assert model.calls == 1


@pytest.mark.asyncio
async def test_truncated_structured_output_does_not_retry():
    class Raw:
        additional_kwargs = {}
        response_metadata = {"finish_reason": "length"}

    model = StubModel([{"raw": Raw(), "parsed": None, "parsing_error": ValueError("truncated")}])
    with pytest.raises(InterpretationError) as exc:
        await parse_interpretation("질문", {}, model)
    assert exc.value.code == "PARSER_TRUNCATED"
    assert model.calls == 1


@pytest.mark.asyncio
@pytest.mark.skipif(not os.getenv("V4_ATOMIC_SMOKE"), reason="opt-in live model call")
async def test_live_model_accepts_atomic_json_schema():
    from langchain_openai import ChatOpenAI

    model = ChatOpenAI(
        model=os.getenv("OPENAI_AGENT_MODEL", "gpt-5.6-luna"),
        api_key=os.environ["OPENAI_API_KEY"],
    )
    result = await parse_interpretation(
        "갈비탕 메뉴 알려줘",
        {"reference_now": "2026-09-23T09:00:00+09:00", "timezone": "Asia/Seoul"},
        model,
    )
    assert result.status == "unsupported"
