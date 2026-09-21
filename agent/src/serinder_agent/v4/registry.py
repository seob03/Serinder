"""등록된 v4 workflow와 진입 요구사항."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


WorkflowId = Literal[
    "list_todos",
    "list_schedule",
    "list_notices",
    "search_notices",
    "create_todo",
    "update_todo",
    "delete_todo",
    "create_todos_from_notices",
    "set_schedule",
    "move_schedule",
    "resize_schedule",
    "clear_schedule",
]


@dataclass(frozen=True)
class WorkflowSpec:
    id: WorkflowId
    request_kind: str
    required_fields: tuple[str, ...] = ()


WORKFLOWS: dict[str, WorkflowSpec] = {
    "list_todos": WorkflowSpec("list_todos", "list_todos"),
    "list_schedule": WorkflowSpec("list_schedule", "list_schedule", ("inputs.period",)),
    "list_notices": WorkflowSpec("list_notices", "list_notices"),
    "search_notices": WorkflowSpec("search_notices", "search_notices", ("inputs.query",)),
    "create_todo": WorkflowSpec("create_todo", "create_todo", ("inputs.title",)),
    "update_todo": WorkflowSpec("update_todo", "update_todo", ("inputs.target_query",)),
    "delete_todo": WorkflowSpec("delete_todo", "delete_todo", ("inputs.target_query",)),
    "create_todos_from_notices": WorkflowSpec(
        "create_todos_from_notices", "create_todos_from_notices"
    ),
    "set_schedule": WorkflowSpec(
        "set_schedule", "set_schedule",
        ("inputs.target_query", "inputs.date", "inputs.start"),
    ),
    "move_schedule": WorkflowSpec(
        "move_schedule", "move_schedule",
        ("inputs.target_query", "inputs.date", "inputs.start"),
    ),
    "resize_schedule": WorkflowSpec(
        "resize_schedule", "resize_schedule",
        ("inputs.target_query", "inputs.duration_minutes"),
    ),
    "clear_schedule": WorkflowSpec(
        "clear_schedule", "clear_schedule",
        ("inputs.target_query", "inputs.mode"),
    ),
}


__all__ = ["WORKFLOWS", "WorkflowId", "WorkflowSpec"]
