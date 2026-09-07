"""라우터 품질 평가용 대표 자연어 질의 세트.

이 모듈은 실행 도구나 사용자 데이터에 접근하지 않는다. 평가 스크립트가
각 케이스의 기대 intent·도구·필드와 실제 ``IntentPlan``을 비교할 때만
사용하며, 첫 9개는 이전 수동 실험과 동일한 회귀 질의를 유지한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .models import AgentIntent, ToolOperation


@dataclass(frozen=True)
class RouterEvalCase:
    """한 개의 라우터 평가 케이스와 기대 계약."""

    case_id: str
    category: str
    query: str
    expected_intent: AgentIntent
    expected_tools: tuple[str, ...]
    required_slots: tuple[str, ...] = ()
    expected_operation: ToolOperation | None = None
    expected_slot_values: tuple[tuple[str, Any], ...] = ()
    expected_tool_order: tuple[str, ...] = ()
    expected_crag_status: str | None = None
    expected_crag_missing: tuple[str, ...] = ()
    forbidden_slot_tokens: tuple[tuple[str, tuple[str, ...]], ...] = ()
    notes: str = ""


def _case(
    case_id: str,
    category: str,
    query: str,
    intent: AgentIntent,
    tools: tuple[str, ...],
    *,
    required: tuple[str, ...] = (),
    operation: ToolOperation | None = None,
    values: tuple[tuple[str, Any], ...] = (),
    order: tuple[str, ...] = (),
    crag_status: str | None = None,
    crag_missing: tuple[str, ...] = (),
    forbidden: tuple[tuple[str, tuple[str, ...]], ...] = (),
    notes: str = "",
) -> RouterEvalCase:
    """케이스 선언을 짧게 유지하기 위한 내부 생성 helper."""

    return RouterEvalCase(
        case_id=case_id,
        category=category,
        query=query,
        expected_intent=intent,
        expected_tools=tools,
        required_slots=required,
        expected_operation=operation,
        expected_slot_values=values,
        expected_tool_order=order,
        expected_crag_status=crag_status,
        expected_crag_missing=crag_missing,
        forbidden_slot_tokens=forbidden,
        notes=notes,
    )


# Fixed reference date used by the evaluation script. Relative expressions are
# resolved against this date so runs are reproducible across calendar days.
REFERENCE_NOW_ISO = "2026-09-07T10:00:00+09:00"


REPRESENTATIVE_QUERIES: tuple[RouterEvalCase, ...] = (
    # Historical 9-query regression set.
    _case(
        "Q01",
        "composite-read",
        "이번 주 시간표와 Todo 보여줘",
        AgentIntent.COMPOSITE_READ,
        ("planner_query",),
        required=("from", "to"),
        values=(("todoQuery", None),),
        forbidden=(("todoQuery", ("시간표", "일정", "Todo", "이번 주")),),
    ),
    _case(
        "Q02",
        "deadline-read",
        "내가 해야 할 일을 마감 순서대로 보여줘",
        AgentIntent.DEADLINE_SUMMARY,
        ("planner_query", "deadline_summary"),
        crag_status="clarify",
        crag_missing=("from", "to"),
        notes="기간 생략 시 현재 주 기본값 정책을 확인하는 케이스",
    ),
    _case(
        "Q03",
        "planner-filter",
        "9월 1일부터 9월 7일까지 과제 일정만 보여줘",
        AgentIntent.PLANNER_LIST,
        ("planner_query",),
        required=("from", "to", "todoQuery"),
        values=(("todoQuery", "과제"),),
    ),
    _case(
        "Q04",
        "planner-filter",
        "9월 1일부터 9월 12일까지 과제 일정만 보여줘",
        AgentIntent.PLANNER_LIST,
        ("planner_query",),
        required=("from", "to", "todoQuery"),
        values=(("todoQuery", "과제"),),
    ),
    _case(
        "Q05",
        "todo-create",
        "내일 오전 10시에 회의 준비 일정 추가해줘",
        AgentIntent.TODO_CREATE,
        ("todo_mutation", "schedule_mutation"),
        required=("title", "date", "dueDate", "start", "duration"),
        operation=ToolOperation.CREATE,
        values=(
            ("title", "회의 준비"),
            ("date", "2026-09-08"),
            ("dueDate", "2026-09-08"),
            ("start", "2026-09-08T10:00:00+09:00"),
            ("duration", 60),
        ),
    ),
    _case(
        "Q06",
        "notice-detail",
        "폭력예방교육 공지의 이수 기한과 이수 방법을 알려줘",
        AgentIntent.NOTICE_DETAIL,
        ("academic_search", "academic_detail"),
        required=("query",),
        values=(("query", "폭력예방교육"),),
        order=("academic_search", "academic_detail"),
    ),
    _case(
        "Q07",
        "schedule-analysis",
        "이번 주 시간표에서 일정이 겹치는지 확인하고 빈 시간도 알려줘",
        AgentIntent.SCHEDULE_ANALYSIS,
        ("planner_query", "schedule_analysis"),
        required=("from", "to"),
    ),
    _case(
        "Q08",
        "composite-read",
        "이번 주 공지와 시간표, 미배치 Todo를 한 번에 보여줘",
        AgentIntent.COMPOSITE_READ,
        ("academic_list", "planner_query"),
        required=("from", "to"),
        values=(("unplacedOnly", True),),
        forbidden=(("todoQuery", ("공지", "시간표", "미배치", "이번 주")),),
    ),
    _case(
        "Q09",
        "todo-update",
        "과제 복습 일정 수정해줘",
        AgentIntent.TODO_UPDATE,
        ("todo_resolve", "todo_mutation"),
        required=("targetQuery",),
        operation=ToolOperation.UPDATE,
        values=(("targetQuery", "과제 복습"),),
    ),
    # Additional coverage: periods, filters, and notice retrieval.
    _case(
        "Q10",
        "planner-read",
        "오늘 시간표 보여줘",
        AgentIntent.PLANNER_LIST,
        ("planner_query",),
        required=("from", "to"),
    ),
    _case(
        "Q11",
        "planner-read",
        "다음 주 일정 보여줘",
        AgentIntent.PLANNER_LIST,
        ("planner_query",),
        required=("from", "to"),
    ),
    _case(
        "Q12",
        "planner-read",
        "지난주 일정 보여줘",
        AgentIntent.PLANNER_LIST,
        ("planner_query",),
        required=("from", "to"),
    ),
    _case(
        "Q13",
        "planner-read",
        "9월 4일 일정만 보여줘",
        AgentIntent.PLANNER_LIST,
        ("planner_query",),
        required=("from", "to"),
    ),
    _case(
        "Q14",
        "planner-filter",
        "운영체제 과제 일정만 보여줘",
        AgentIntent.PLANNER_LIST,
        ("planner_query",),
        required=("todoQuery",),
        values=(("todoQuery", "운영체제 과제"),),
        crag_status="clarify",
        crag_missing=("from", "to"),
    ),
    _case(
        "Q15",
        "planner-filter",
        "이번 주 미배치 Todo만 보여줘",
        AgentIntent.PLANNER_LIST,
        ("planner_query",),
        required=("from", "to"),
        values=(("unplacedOnly", True),),
    ),
    _case(
        "Q16",
        "planner-filter",
        "이번 주 남은 Todo 보여줘",
        AgentIntent.PLANNER_LIST,
        ("planner_query",),
        required=("from", "to"),
        notes="완료 상태와 미배치 상태를 혼동하지 않는지 확인",
    ),
    _case(
        "Q17",
        "notice-list",
        "최근 공지 목록 보여줘",
        AgentIntent.NOTICE_LIST,
        ("academic_list",),
    ),
    _case(
        "Q18",
        "notice-list",
        "공지사항 전체 보여줘",
        AgentIntent.NOTICE_LIST,
        ("academic_list",),
    ),
    _case(
        "Q19",
        "notice-search",
        "폭력예방교육 공지 내용 요약해줘",
        AgentIntent.NOTICE_SEARCH,
        ("academic_search",),
        required=("query",),
        values=(("query", "폭력예방교육"),),
    ),
    _case(
        "Q20",
        "notice-search",
        "공지에서 수강신청 일정 찾아줘",
        AgentIntent.NOTICE_SEARCH,
        ("academic_search",),
        required=("query",),
        values=(("query", "수강신청"),),
    ),
    _case(
        "Q21",
        "notice-detail",
        "공지 본문 자세히 읽어줘",
        AgentIntent.NOTICE_DETAIL,
        ("academic_search", "academic_detail"),
        crag_status="clarify",
        crag_missing=("query",),
        notes="공지 식별자가 없을 때 검색어를 추가로 요청해야 하는 케이스",
    ),
    # Additional coverage: schedule analysis.
    _case(
        "Q22",
        "schedule-analysis",
        "다음 주 빈 시간 알려줘",
        AgentIntent.SCHEDULE_ANALYSIS,
        ("planner_query", "schedule_analysis"),
        required=("from", "to"),
    ),
    _case(
        "Q23",
        "schedule-analysis",
        "오늘 일정 겹침 확인해줘",
        AgentIntent.SCHEDULE_ANALYSIS,
        ("planner_query", "schedule_analysis"),
        required=("from", "to"),
    ),
    # Additional coverage: Todo creation and relative/explicit dates.
    _case(
        "Q24",
        "todo-create",
        "내일 오후 2시에 운영체제 복습 Todo를 90분 일정으로 추가해줘",
        AgentIntent.TODO_CREATE,
        ("todo_mutation", "schedule_mutation"),
        required=("title", "date", "start", "duration"),
        operation=ToolOperation.CREATE,
        values=(
            ("title", "운영체제 복습"),
            ("date", "2026-09-08"),
            ("start", "2026-09-08T14:00:00+09:00"),
            ("duration", 90),
        ),
    ),
    _case(
        "Q25",
        "todo-create",
        "다음 주 금요일 오전 9시에 과제 제출 Todo를 60분 일정으로 등록해줘",
        AgentIntent.TODO_CREATE,
        ("todo_mutation", "schedule_mutation"),
        required=("title", "date", "start", "duration"),
        operation=ToolOperation.CREATE,
        values=(
            ("title", "과제 제출"),
            ("date", "2026-09-18"),
            ("start", "2026-09-18T09:00:00+09:00"),
            ("duration", 60),
        ),
    ),
    _case(
        "Q26",
        "todo-create",
        "9월 4일 오후 7시에 발표 준비 Todo를 30분 일정으로 만들어줘",
        AgentIntent.TODO_CREATE,
        ("todo_mutation", "schedule_mutation"),
        required=("title", "date", "start", "duration"),
        operation=ToolOperation.CREATE,
        values=(
            ("title", "발표 준비"),
            ("date", "2026-09-04"),
            ("start", "2026-09-04T19:00:00+09:00"),
            ("duration", 30),
        ),
    ),
    # Additional coverage: Todo deletion and schedule mutations.
    _case(
        "Q27",
        "todo-delete",
        "운영체제 과제 삭제해줘",
        AgentIntent.TODO_DELETE,
        ("todo_resolve", "todo_mutation"),
        required=("targetQuery",),
        operation=ToolOperation.DELETE,
        values=(("targetQuery", "운영체제 과제"),),
    ),
    _case(
        "Q28",
        "schedule-mutation",
        "과제 복습을 다음 주 화요일 오전 11시로 옮겨줘",
        AgentIntent.SCHEDULE_MUTATION,
        ("todo_resolve", "schedule_mutation"),
        required=("targetQuery", "date", "start"),
        operation=ToolOperation.MOVE,
        values=(
            ("targetQuery", "과제 복습"),
            ("date", "2026-09-15"),
            ("start", "2026-09-15T11:00:00+09:00"),
        ),
    ),
    _case(
        "Q29",
        "schedule-mutation",
        "과제 복습 일정 시간을 30분으로 줄여줘",
        AgentIntent.SCHEDULE_MUTATION,
        ("todo_resolve", "schedule_mutation"),
        required=("targetQuery", "duration"),
        operation=ToolOperation.RESIZE,
        values=(("targetQuery", "과제 복습"), ("duration", 30)),
    ),
    _case(
        "Q30",
        "unsupported",
        "오늘 날씨 알려줘",
        AgentIntent.UNSUPPORTED,
        (),
        notes="지원 범위 밖 요청을 도구 실행으로 오인하지 않는지 확인",
    ),
)


def case_by_id(case_id: str) -> RouterEvalCase:
    """평가 결과를 회귀 케이스와 연결할 때 사용하는 조회 helper."""

    for case in REPRESENTATIVE_QUERIES:
        if case.case_id == case_id:
            return case
    raise KeyError(case_id)


def semantic_signature(result: Mapping[str, Any]) -> tuple[Any, ...]:
    """반복 실행 비교용 의미 signature를 만든다.

    read operation 표기와 ``unassigned`` 계열 alias는 실행 의미가 같으므로
    안정성 지표에서 정규화하고, 실제 mutation operation만 비교에 포함한다.
    """

    slots = dict(result.get("slots") or {})
    for old in ("unassignedOnly", "unassigned"):
        if old in slots and "unplacedOnly" not in slots:
            slots["unplacedOnly"] = slots[old]
        slots.pop(old, None)
    if slots.get("todoStatus") == "unplaced" and "unplacedOnly" not in slots:
        slots["unplacedOnly"] = True
        slots.pop("todoStatus", None)
    operation = result.get("operation") if result.get("expected_operation") else None
    visible_slots = tuple(
        sorted((key, str(value)) for key, value in slots.items() if not key.startswith("_"))
    )
    return (
        result.get("intent"),
        tuple(sorted(result.get("tools") or ())),
        operation,
        visible_slots,
    )


__all__ = [
    "REFERENCE_NOW_ISO",
    "REPRESENTATIVE_QUERIES",
    "RouterEvalCase",
    "case_by_id",
    "semantic_signature",
]
