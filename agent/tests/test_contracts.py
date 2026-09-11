import pytest

from serinder_agent.contracts import validate_tool_call
from serinder_agent.models import ToolCallSpec, ToolName


def test_todo_create_requires_title_but_not_due_date():
    result = validate_tool_call(
        ToolCallSpec(tool=ToolName.TODO_MUTATION, operation="create", args={})
    )

    assert result.allowed is False
    assert result.missing_fields == ["title"]


def test_todo_update_requires_item_id_and_at_least_one_changed_field():
    missing_target = validate_tool_call(
        ToolCallSpec(tool=ToolName.TODO_MUTATION, operation="update", args={"title": "새 제목"})
    )
    missing_change = validate_tool_call(
        ToolCallSpec(tool=ToolName.TODO_MUTATION, operation="update", args={"itemId": "todo-1"})
    )

    assert missing_target.missing_fields == ["itemId"]
    assert missing_change.missing_fields == ["changes"]


def test_todo_update_allows_pending_target_until_candidate_selection():
    pending = validate_tool_call(
        ToolCallSpec(
            tool=ToolName.TODO_MUTATION,
            operation="update",
            args={"itemId": "__pending_todo_id__"},
        )
    )

    assert pending.allowed is True


def test_schedule_place_requires_todo_id_date_start_and_duration():
    result = validate_tool_call(
        ToolCallSpec(
            tool=ToolName.SCHEDULE_MUTATION,
            operation="place",
            args={"todoId": "todo-1", "date": "2026-09-08"},
        )
    )

    assert result.allowed is False
    assert result.missing_fields == ["start", "duration"]


def test_schedule_move_allows_date_only_relocation():
    result = validate_tool_call(
        ToolCallSpec(
            tool=ToolName.SCHEDULE_MUTATION,
            operation="move",
            args={"todoId": "todo-1", "date": "2026-09-11"},
        )
    )

    assert result.allowed is True


@pytest.mark.parametrize("operation", ["place", "resize"])
def test_schedule_duration_must_use_thirty_minute_steps(operation):
    args = {
        "todoId": "todo-1",
        "duration": 45,
    }
    if operation == "place":
        args.update({
            "date": "2026-09-08",
            "start": "2026-09-08T10:00:00+09:00",
        })

    result = validate_tool_call(
        ToolCallSpec(tool=ToolName.SCHEDULE_MUTATION, operation=operation, args=args)
    )

    assert result.allowed is False
    assert result.missing_fields == ["duration"]
    assert "30분" in (result.reason or "")


def test_read_tools_allow_current_week_defaults_without_user_range():
    result = validate_tool_call(
        ToolCallSpec(tool=ToolName.PLANNER_QUERY, operation="query", args={"from": "2026-09-07", "to": "2026-09-13"})
    )

    assert result.allowed is True
    assert result.missing_fields == []


def test_unknown_operation_is_rejected():
    with pytest.raises(ValueError):
        ToolCallSpec(tool=ToolName.TODO_MUTATION, operation="publish", args={})
