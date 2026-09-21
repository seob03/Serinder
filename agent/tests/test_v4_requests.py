from __future__ import annotations

from datetime import datetime

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import ValidationError

from serinder_agent.v4.models import (
    ClearScheduleRequest,
    CompoundRequest,
    CreateTodoRequest,
    CreateTodosFromNoticesRequest,
    Deadline,
    DeleteTodoRequest,
    ListScheduleRequest,
    ListTodosRequest,
    MoveScheduleRequest,
    ResizeScheduleRequest,
    RequestOutput,
    ScheduledTiming,
    Timing,
    UnsupportedRequest,
    UpdateTodoRequest,
)
from serinder_agent.v4.request_parser import parse_request
from serinder_agent.v4.routing import route_request


NOW = datetime.fromisoformat("2026-09-21T12:00:00+09:00")


def test_request_output_converts_to_an_openai_object_schema():
    parameters = convert_to_openai_tool(RequestOutput)["function"]["parameters"]

    assert parameters["type"] == "object"


@pytest.fixture
def scheduled_request() -> CreateTodoRequest:
    return CreateTodoRequest.model_validate({
        "request_id": "req-scheduled",
        "revision": 1,
        "status": "draft",
        "kind": "create_todo",
        "inputs": {
            "title": "미팅",
            "timing": {
                "kind": "scheduled",
                "date": "2026-09-22",
                "start": "10:00",
                "duration_minutes": 60,
            },
        },
        "defaults": [{"field": "duration_minutes", "value": 60}],
        "timezone": "Asia/Seoul",
        "reference_now": NOW,
    })


@pytest.fixture
def deadline_request() -> CreateTodoRequest:
    return CreateTodoRequest.model_validate({
        "request_id": "req-deadline",
        "kind": "create_todo",
        "inputs": {
            "title": "과제 제출",
            "timing": {"kind": "dated", "date": "2026-09-25"},
            "deadline": {
                "value": "2026-09-25T23:00:00+09:00",
                "source": "user",
            },
        },
        "timezone": "Asia/Seoul",
        "reference_now": NOW,
    })


@pytest.fixture
def request_cases():
    return {
        "scheduled_create": CreateTodoRequest.model_validate({
            "request_id": "1", "kind": "create_todo",
            "inputs": {"title": "미팅", "timing": {
                "kind": "scheduled", "date": "2026-09-22", "start": "10:00",
            }},
        }),
        "dated_create": CreateTodoRequest.model_validate({
            "request_id": "2", "kind": "create_todo",
            "inputs": {"title": "미팅", "timing": {
                "kind": "dated", "date": "2026-09-22",
            }},
        }),
        "unscheduled_create": CreateTodoRequest.model_validate({
            "request_id": "3", "kind": "create_todo",
            "inputs": {"title": "미팅", "timing": {"kind": "unscheduled"}},
        }),
        "deadline_create": CreateTodoRequest.model_validate({
            "request_id": "4", "kind": "create_todo",
            "inputs": {
                "title": "과제 제출",
                "timing": {"kind": "dated", "date": "2026-09-25"},
                "deadline": {"value": "2026-09-25T23:00:00+09:00", "source": "user"},
            },
        }),
        "deadline_and_schedule": CreateTodoRequest.model_validate({
            "request_id": "5", "kind": "create_todo",
            "inputs": {
                "title": "과제 작업",
                "timing": {
                    "kind": "scheduled", "date": "2026-09-23", "start": "14:00",
                    "duration_minutes": 120,
                },
                "deadline": {"value": "2026-09-25T23:00:00+09:00", "source": "user"},
            },
        }),
        "time_without_date": CreateTodoRequest.model_validate({
            "request_id": "6", "kind": "create_todo",
            "inputs": {"title": "미팅", "timing": {
                "kind": "scheduled", "date": None, "start": "10:00",
            }},
        }),
        "missing_title": CreateTodoRequest.model_validate({
            "request_id": "7", "kind": "create_todo",
            "inputs": {"title": None, "timing": {"kind": "unscheduled"}},
        }),
        "move_existing": MoveScheduleRequest.model_validate({
            "request_id": "8", "kind": "move_schedule",
            "inputs": {"target_query": "기존 미팅", "date": "2026-09-23", "start": "11:00"},
        }),
        "resize_existing": ResizeScheduleRequest.model_validate({
            "request_id": "9", "kind": "resize_schedule",
            "inputs": {"target_query": "기존 미팅", "duration_minutes": 90},
        }),
        "clear_existing": ClearScheduleRequest.model_validate({
            "request_id": "10", "kind": "clear_schedule",
            "inputs": {"target_query": "기존 미팅", "mode": "time_only"},
        }),
        "ambiguous_delete": DeleteTodoRequest.model_validate({
            "request_id": "11", "kind": "delete_todo",
            "inputs": {"target_query": None},
        }),
        "unsupported": UnsupportedRequest.model_validate({
            "request_id": "12", "kind": "unsupported",
            "inputs": {"reason": "email_sending_capability_missing"},
        }),
    }


def test_scheduled_creation_uses_one_workflow(scheduled_request):
    decision = route_request(scheduled_request)

    assert decision.route == "fixed"
    assert decision.workflow_id == "create_todo"
    assert scheduled_request.inputs.timing.kind == "scheduled"
    assert decision.missing_fields == []


def test_deadline_is_not_a_schedule(deadline_request):
    assert deadline_request.inputs.deadline is not None
    assert deadline_request.inputs.timing.kind != "scheduled"


def test_twelve_request_shapes_are_typed_and_routed(request_cases):
    assert len(request_cases) == 12

    decisions = {name: route_request(request) for name, request in request_cases.items()}

    assert decisions["scheduled_create"].route == "fixed"
    assert decisions["dated_create"].route == "fixed"
    assert decisions["unscheduled_create"].route == "fixed"
    assert decisions["deadline_create"].route == "fixed"
    assert decisions["deadline_and_schedule"].route == "fixed"
    assert decisions["time_without_date"].missing_fields == ["inputs.timing.date"]
    assert decisions["missing_title"].missing_fields == ["inputs.title"]
    assert decisions["move_existing"].workflow_id == "move_schedule"
    assert decisions["resize_existing"].workflow_id == "resize_schedule"
    assert decisions["clear_existing"].workflow_id == "clear_schedule"
    assert decisions["ambiguous_delete"].missing_fields == ["inputs.target_query"]
    assert decisions["unsupported"].route == "unsupported"


def test_read_and_notice_workflows_have_fixed_routes():
    requests = [
        ListTodosRequest(request_id="todos", kind="list_todos", inputs={"period": "이번 주"}),
        ListScheduleRequest(request_id="schedule", kind="list_schedule", inputs={"period": "오늘"}),
        CreateTodosFromNoticesRequest(
            request_id="notice", kind="create_todos_from_notices",
            inputs={"course_query": "자료구조"},
        ),
        UpdateTodoRequest(
            request_id="update", kind="update_todo",
            inputs={"target_query": "과제 복습", "title": None, "date": "2026-09-25"},
        ),
    ]

    assert [route_request(request).workflow_id for request in requests] == [
        "list_todos", "list_schedule", "create_todos_from_notices", "update_todo",
    ]


def test_compound_request_is_the_only_composer_route():
    request = CompoundRequest(
        request_id="compound",
        kind="compound",
        inputs={"summary": "빈 시간을 찾아 가장 급한 Todo를 배치"},
    )

    decision = route_request(request)

    assert decision.route == "compose"
    assert decision.workflow_id is None


def test_extra_backend_fields_are_rejected():
    with pytest.raises(ValidationError):
        CreateTodoRequest.model_validate({
            "request_id": "unsafe",
            "kind": "create_todo",
            "inputs": {
                "title": "미팅",
                "timing": {"kind": "unscheduled"},
                "todo_id": "model-invented-id",
            },
        })


class StubRunnable:
    def __init__(self, output):
        self.output = output

    async def ainvoke(self, _messages):
        return self.output


class StubModel:
    def __init__(self, output):
        self.output = output
        self.schema = None

    def with_structured_output(self, schema, **_kwargs):
        self.schema = schema
        return StubRunnable(self.output)


@pytest.mark.asyncio
async def test_parse_request_validates_structured_model_output():
    model = StubModel({
        "kind": "create_todo",
        "inputs": {
            "title": "미팅",
            "timing": {"kind": "scheduled", "date": "2026-09-22", "start": "10:00"},
        },
        "timezone": "Asia/Seoul",
        "reference_now": NOW.isoformat(),
    })

    request = await parse_request(
        "내일 10시에 미팅 잡아줘",
        {"reference_now": NOW, "timezone": "Asia/Seoul"},
        model,
    )

    assert isinstance(request, CreateTodoRequest)
    assert isinstance(request.inputs.timing, ScheduledTiming)
    assert model.schema is not None


@pytest.mark.asyncio
async def test_parse_request_unwraps_the_openai_object_envelope():
    model = StubModel(RequestOutput.model_validate({
        "request": {
            "kind": "list_todos",
            "inputs": {"period": "이번 주"},
        },
    }))

    request = await parse_request(
        "이번 주 Todo 보여줘",
        {"reference_now": NOW, "timezone": "Asia/Seoul"},
        model,
    )

    assert isinstance(request, ListTodosRequest)
    assert request.inputs.period == "이번 주"


@pytest.mark.asyncio
async def test_parse_request_rejects_unknown_kind():
    model = StubModel({
        "kind": "send_email",
        "inputs": {"recipient": "professor"},
    })

    with pytest.raises(ValidationError):
        await parse_request("교수님께 메일 보내줘", {}, model)


def test_timing_adapter_rejects_unknown_variant():
    with pytest.raises(ValidationError):
        Timing.validate_python({"kind": "sometime", "date": "2026-09-22"})


def test_deadline_rejects_model_invented_metadata():
    with pytest.raises(ValidationError):
        Deadline.model_validate({
            "value": "2026-09-25T23:00:00+09:00",
            "source": "user",
            "confidence": 0.99,
        })
