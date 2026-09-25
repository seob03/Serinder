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
    connected: bool = True
    interpretation_hint: str = ""


WORKFLOWS: dict[str, WorkflowSpec] = {
    "list_todos": WorkflowSpec(
        "list_todos",
        "list_todos",
        interpretation_hint=(
            "Todo 목록 조회; 기간은 inputs.period, 완료 범위는 "
            "inputs.completion_filter(incomplete_only/completed_only/all)에 보존"
        ),
    ),
    "list_schedule": WorkflowSpec("list_schedule", "list_schedule", ("inputs.period",), interpretation_hint="시간표 조회; 조회 기간은 inputs.period"),
    "list_notices": WorkflowSpec("list_notices", "list_notices", interpretation_hint="공지 목록 조회; 과목·기간 조건 보존"),
    "search_notices": WorkflowSpec("search_notices", "search_notices", ("inputs.query",), interpretation_hint="공지 키워드 검색; 검색어는 inputs.query"),
    "create_todo": WorkflowSpec("create_todo", "create_todo", ("inputs.title",), interpretation_hint="새 Todo 생성; 날짜·계획 시각·마감은 서로 구분"),
    "update_todo": WorkflowSpec("update_todo", "update_todo", ("inputs.target_query",), interpretation_hint="기존 Todo 제목·마감일·시간표 배치일·과목·완료 상태 수정; 날짜는 date_role로 구분"),
    "delete_todo": WorkflowSpec("delete_todo", "delete_todo", ("inputs.target_query",), interpretation_hint="기존 Todo 자체 삭제"),
    "create_todos_from_notices": WorkflowSpec(
        "create_todos_from_notices", "create_todos_from_notices",
        connected=False, interpretation_hint="공지 기반 Todo 생성; 현재 실행 미연결"
    ),
    "set_schedule": WorkflowSpec(
        "set_schedule", "set_schedule",
        ("inputs.target_query", "inputs.date"),
        interpretation_hint="기존 Todo를 지정 날짜 또는 날짜·시각에 시간표 배치",
    ),
    "move_schedule": WorkflowSpec(
        "move_schedule", "move_schedule",
        ("inputs.target_query", "inputs.date"),
        interpretation_hint="이미 배치된 Todo의 날짜 또는 날짜·시각 이동",
    ),
    "resize_schedule": WorkflowSpec(
        "resize_schedule", "resize_schedule",
        ("inputs.target_query", "inputs.duration_minutes"),
        interpretation_hint="이미 배치된 Todo의 소요 시간 변경",
    ),
    "clear_schedule": WorkflowSpec(
        "clear_schedule", "clear_schedule",
        ("inputs.target_query", "inputs.mode"),
        interpretation_hint="Todo는 남기고 시간표 배치만 제거하거나 보관함 이동",
    ),
}


__all__ = ["WORKFLOWS", "WorkflowId", "WorkflowSpec"]
