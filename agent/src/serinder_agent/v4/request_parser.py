"""자연어를 typed Request로 변환한다."""
from __future__ import annotations

from typing import Any
from uuid import uuid4

from .models import REQUEST_ADAPTER, Request, RequestOutput
from .prompts import request_messages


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


__all__ = ["parse_request"]
