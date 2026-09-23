"""Request를 등록된 workflow로 결정적으로 연결한다."""
from __future__ import annotations

from typing import Any

from .models import (
    CreateTodoRequest,
    CreateTodosFromNoticesRequest,
    Request,
    RouteDecision,
    ScheduledTiming,
    UnsupportedRequest,
    UpdateTodoRequest,
)
from .registry import WORKFLOWS


def _value_at(request: Any, path: str) -> Any:
    value = request
    for name in path.split("."):
        value = getattr(value, name, None)
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _missing_fields(request: Request, required: tuple[str, ...]) -> list[str]:
    return [path for path in required if _value_at(request, path) is None]


def route_request(request: Request) -> RouteDecision:
    if isinstance(request, UnsupportedRequest):
        return RouteDecision(route="unsupported")
    if request.kind == "compound":
        return RouteDecision(route="compose")

    spec = WORKFLOWS.get(request.kind)
    if spec is None:
        return RouteDecision(route="unsupported")

    missing = _missing_fields(request, spec.required_fields)
    if isinstance(request, CreateTodoRequest):
        timing = request.inputs.timing
        if timing.kind == "dated" and timing.date is None:
            missing.append("inputs.timing.date")
        if isinstance(timing, ScheduledTiming):
            if timing.date is None:
                missing.append("inputs.timing.date")
            if timing.start is None:
                missing.append("inputs.timing.start")
    elif isinstance(request, CreateTodosFromNoticesRequest):
        inputs = request.inputs
        if not any((inputs.course_query, inputs.notice_query, inputs.period)):
            missing.append("inputs.source_query")
    elif isinstance(request, UpdateTodoRequest):
        inputs = request.inputs
        if not any((
            inputs.title is not None,
            inputs.subject is not None,
            inputs.date is not None,
            inputs.completed is not None,
        )):
            missing.append("inputs.changes")
        if inputs.date is not None and inputs.date_role is None:
            missing.append("inputs.date_role")
        if inputs.date is None and inputs.date_role is not None:
            missing.append("inputs.date")

    if missing:
        return RouteDecision(
            route="needs_input",
            workflow_id=spec.id,
            missing_fields=list(dict.fromkeys(missing)),
        )
    return RouteDecision(route="fixed", workflow_id=spec.id)


__all__ = ["route_request"]
