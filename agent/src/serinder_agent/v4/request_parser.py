"""자연어를 typed Request로 변환한다."""
from __future__ import annotations

from typing import Any
from uuid import uuid4
from time import perf_counter

import openai

from .interpretation_models import Interpretation, InterpretationOutput
from .models import REQUEST_ADAPTER, Request, RequestOutput
from .prompts import interpretation_messages, request_messages


def _openai_supported_schema(value: Any) -> Any:
    """Keep the strict schema while translating unsupported discriminated unions."""
    if isinstance(value, list):
        return [_openai_supported_schema(item) for item in value]
    if not isinstance(value, dict):
        return value

    supported: dict[str, Any] = {}
    for key, child in value.items():
        if key == "discriminator":
            continue
        supported["anyOf" if key == "oneOf" else key] = _openai_supported_schema(child)
    return supported


def _interpretation_response_schema() -> dict[str, Any]:
    function = openai.pydantic_function_tool(InterpretationOutput)["function"]
    response_format = {
        "name": function["name"],
        "strict": True,
        "schema": _openai_supported_schema(function["parameters"]),
    }
    if "description" in function:
        response_format["description"] = function["description"]
    return response_format


INTERPRETATION_RESPONSE_SCHEMA = _interpretation_response_schema()


class InterpretationError(ValueError):
    def __init__(self, code: str, *, retry_count: int = 0):
        self.code = code
        self.retry_count = retry_count
        super().__init__(code)


def _refused(raw: Any) -> bool:
    if isinstance(raw, dict):
        return bool(raw.get("refusal"))
    return bool(getattr(raw, "additional_kwargs", {}).get("refusal"))


def _truncated(raw: Any) -> bool:
    metadata = raw.get("response_metadata", {}) if isinstance(raw, dict) else getattr(raw, "response_metadata", {})
    return metadata.get("finish_reason") == "length"


def _add_usage(telemetry: dict[str, Any] | None, raw: Any) -> None:
    if telemetry is None:
        return
    usage = raw.get("usage_metadata", {}) if isinstance(raw, dict) else getattr(raw, "usage_metadata", {})
    usage = usage or {}
    details = usage.get("input_token_details") or {}
    for key, amount in (
        ("input_tokens", usage.get("input_tokens")),
        ("output_tokens", usage.get("output_tokens")),
        ("cache_tokens", details.get("cache_read")),
    ):
        telemetry[key] += int(amount or 0)


async def parse_interpretation(
    text: str, context: dict[str, Any] | None, model: Any,
    *, telemetry: dict[str, Any] | None = None,
) -> Interpretation:
    started = perf_counter()
    if telemetry is not None:
        telemetry.update(retry_count=0, input_tokens=0, output_tokens=0, cache_tokens=0)
    try:
        if model is None:
            raise InterpretationError("PARSER_UNAVAILABLE")
        try:
            runnable = model.with_structured_output(
                INTERPRETATION_RESPONSE_SCHEMA,
                method="json_schema",
                strict=True,
                include_raw=True,
            )
        except (TypeError, ValueError) as exc:
            raise InterpretationError("PARSER_CONFIGURATION_ERROR") from exc

        messages = interpretation_messages(text, context)
        for attempt in range(2):
            if telemetry is not None:
                telemetry["retry_count"] = attempt
            try:
                envelope = await runnable.ainvoke(messages)
            except (openai.APITimeoutError, TimeoutError) as exc:
                raise InterpretationError("PARSER_TIMEOUT", retry_count=attempt) from exc
            except openai.AuthenticationError as exc:
                raise InterpretationError("PARSER_AUTH_FAILED", retry_count=attempt) from exc
            except openai.BadRequestError as exc:
                raise InterpretationError("PARSER_CONFIGURATION_ERROR", retry_count=attempt) from exc
            except openai.RateLimitError as exc:
                raise InterpretationError("PARSER_RATE_LIMIT", retry_count=attempt) from exc
            except openai.APIConnectionError as exc:
                raise InterpretationError("PARSER_NETWORK_ERROR", retry_count=attempt) from exc
            except openai.LengthFinishReasonError as exc:
                raise InterpretationError("PARSER_TRUNCATED", retry_count=attempt) from exc
            except (TypeError, ValueError) as exc:
                # Schema 거부/설정 오류는 입력을 재시도해도 해결되지 않는다.
                raise InterpretationError("PARSER_CONFIGURATION_ERROR", retry_count=attempt) from exc
            except Exception as exc:
                raise InterpretationError("PARSER_CALL_FAILED", retry_count=attempt) from exc

            if isinstance(envelope, dict) and {"raw", "parsed", "parsing_error"} <= set(envelope):
                _add_usage(telemetry, envelope["raw"])
                if _refused(envelope["raw"]):
                    raise InterpretationError("PARSER_REFUSED", retry_count=attempt)
                if _truncated(envelope["raw"]):
                    raise InterpretationError("PARSER_TRUNCATED", retry_count=attempt)
                value = envelope["parsed"]
            else:
                _add_usage(telemetry, envelope)
                value = envelope
            try:
                return InterpretationOutput.model_validate(value).interpretation
            except (TypeError, ValueError):
                if attempt == 1:
                    raise InterpretationError("PARSER_OUTPUT_INVALID", retry_count=1) from None
                messages = [*messages, {"role": "user", "content": "출력 형식을 맞춰 다시 작성하세요."}]
        raise InterpretationError("PARSER_OUTPUT_INVALID", retry_count=1)
    finally:
        if telemetry is not None:
            telemetry["latency_ms"] = round((perf_counter() - started) * 1000, 2)


def _structured_value(envelope: Any) -> Any:
    if isinstance(envelope, dict) and {"raw", "parsed", "parsing_error"} <= set(envelope):
        parsed = envelope.get("parsed")
        if parsed is not None:
            return parsed
        raw = envelope.get("raw")
        calls = getattr(raw, "tool_calls", None) or []
        if calls:
            return calls[0].get("args")
        error = envelope.get("parsing_error")
        raise error or ValueError("structured model returned no parsed value")
    return envelope


async def parse_request(text: str, context: dict[str, Any] | None, model) -> Request:
    if model is None:
        return REQUEST_ADAPTER.validate_python({
            "request_id": str(uuid4()),
            "kind": "unsupported",
            "inputs": {"reason": "request_interpreter_unavailable"},
        })

    try:
        runnable = model.with_structured_output(
            RequestOutput,
            method="function_calling",
            include_raw=True,
        )
    except TypeError as exc:
        if "include_raw" not in str(exc):
            raise
        runnable = model.with_structured_output(RequestOutput, method="function_calling")

    raw = _structured_value(await runnable.ainvoke(request_messages(text, context)))
    if hasattr(raw, "request"):
        raw = raw.request
    if hasattr(raw, "root"):
        raw = raw.root
    if hasattr(raw, "model_dump"):
        raw = raw.model_dump()
    if isinstance(raw, dict) and set(raw) == {"request"}:
        raw = raw["request"]
    if isinstance(raw, dict) and set(raw) == {"root"}:
        raw = raw["root"]
    if not isinstance(raw, dict):
        raise ValueError("structured request output must be an object")

    server_context = context or {}
    candidate = dict(raw)
    candidate.update({
        "request_id": str(uuid4()),
        "revision": 1,
        "status": "unsupported" if candidate.get("kind") == "unsupported" else "draft",
        "timezone": str(server_context.get("timezone") or "Asia/Seoul"),
        "reference_now": server_context.get("reference_now"),
    })
    return REQUEST_ADAPTER.validate_python(candidate)


__all__ = ["InterpretationError", "parse_interpretation", "parse_request"]
