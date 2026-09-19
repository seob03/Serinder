#!/usr/bin/env python3
"""Fixture 기반 Agent end-to-end 평가.

라우터 계약만 검사하던 기존 평가와 달리, 이 스크립트는 현재 LangGraph를
고정된 in-memory 백엔드에 연결한다. 각 질의는 ``planner_query``·공지 조회·
Todo CRUD·시간표 변경 도구를 실제로 호출하고, 최종 응답과 저장 후 상태를
golden fact와 비교한다. 운영 Java 백엔드나 eCampus에는 요청하지 않는다.

기본 실행은 30개 케이스를 2회 반복해 60회 평가한다.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import logging
import sys
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Callable


AGENT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = AGENT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from langgraph.checkpoint.memory import MemorySaver  # noqa: E402

from serinder_agent.config import Settings  # noqa: E402
from serinder_agent.graph import run_agent  # noqa: E402
from serinder_agent.models import AgentResponse, PlannerRange  # noqa: E402
from serinder_agent.router import create_question_router  # noqa: E402
from serinder_agent.tools_impl import _summarize_deadlines  # noqa: E402


LOGGER = logging.getLogger("fixture-e2e")
FIXTURE_COOKIE = "fixture-session"
REFERENCE_NOW = datetime.fromisoformat("2026-09-07T09:00:00+09:00")


def _dt(value: str | None) -> datetime | None:
    """fixture의 선택적 시간 필드를 안전하게 파싱한다."""

    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    # Date-only Todo deadlines have day precision; the calendar adapter uses
    # Seoul midnight for range comparison without rewriting the stored value.
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=REFERENCE_NOW.tzinfo)


def _fixture_notices(*, include_extended: bool = False) -> list[dict[str, Any]]:
    """공지 검색·상세 의존성을 재현하는 원문 세트.

    ``base``는 기존 회귀 평가와의 비교를 위해 3개 공지만 유지하고,
    ``outcome`` 프로필은 실제 사용자 질문에 등장하는 주제를 추가한다.
    이렇게 해야 공지가 fixture에 없어서 실패하는 인공적인 오판을 피할 수 있다.
    """

    notices = [
        {
            "id": "notice-svp",
            "externalId": "svp-2026",
            "title": "[학부생 의무교육] 2026학년도 폭력예방교육 필수 이수 안내",
            "courseName": "학부생 의무교육",
            "publishedAt": "2026-08-28T09:00:00+09:00",
            "content": "이수 기한은 2026년 9월 30일이며 eCampus 강의 수강 후 퀴즈를 완료하세요.",
            "sourceUrl": "https://fixture.invalid/notices/svp-2026",
        },
        {
            "id": "notice-enroll",
            "externalId": "enroll-2026-2",
            "title": "2026-2 수강신청 기간 일정 안내",
            "courseName": "학사공지",
            "publishedAt": "2026-08-25T09:00:00+09:00",
            "content": "수강신청 기간은 2026년 9월 1일부터 9월 4일까지입니다.",
            "sourceUrl": "https://fixture.invalid/notices/enroll-2026-2",
        },
        {
            "id": "notice-scholarship",
            "externalId": "scholarship-2026",
            "title": "2026-2 국가장학금 신청 안내",
            "courseName": "학생지원",
            "publishedAt": "2026-08-20T09:00:00+09:00",
            "content": "장학금 신청 마감은 2026년 9월 12일입니다.",
            "sourceUrl": "https://fixture.invalid/notices/scholarship-2026",
        },
    ]
    if include_extended:
        notices.extend(
            [
                {
                    "id": "notice-os",
                    "externalId": "os-assignment-2026-2",
                    "title": "운영체제 과제 제출 공지",
                    "courseName": "운영체제",
                    "publishedAt": "2026-08-24T09:00:00+09:00",
                    "content": "과제 제출 마감은 2026년 9월 9일 23시 59분이며 LMS에 업로드하세요.",
                    "sourceUrl": "https://fixture.invalid/notices/os-assignment-2026-2",
                },
                {
                    "id": "notice-capstone",
                    "externalId": "capstone-presentation-2026-2",
                    "title": "캡스톤디자인 발표 준비 공지",
                    "courseName": "캡스톤디자인",
                    "publishedAt": "2026-08-23T09:00:00+09:00",
                    "content": "발표일은 2026년 9월 18일이며 발표자료를 2026년 9월 16일까지 제출하세요.",
                    "sourceUrl": "https://fixture.invalid/notices/capstone-presentation-2026-2",
                },
                {
                    "id": "notice-makeup",
                    "externalId": "os-makeup-2026-2",
                    "title": "운영체제 보강 수업 공지",
                    "courseName": "운영체제",
                    "publishedAt": "2026-08-22T09:00:00+09:00",
                    "content": "보강 수업 시간은 2026년 9월 8일 오후 6시입니다.",
                    "sourceUrl": "https://fixture.invalid/notices/os-makeup-2026-2",
                },
                {
                    "id": "notice-online",
                    "externalId": "online-course-2026-2",
                    "title": "온라인 강의 이수 공지",
                    "courseName": "온라인강의",
                    "publishedAt": "2026-08-21T09:00:00+09:00",
                    "content": "온라인 강의 이수 마감은 2026년 9월 25일입니다.",
                    "sourceUrl": "https://fixture.invalid/notices/online-course-2026-2",
                },
                {
                    "id": "notice-midterm",
                    "externalId": "midterm-2026-2",
                    "title": "2026-2 중간고사 일정 공지",
                    "courseName": "학사공지",
                    "publishedAt": "2026-08-19T09:00:00+09:00",
                    "content": "운영체제 중간고사는 2026년 10월 20일 오전 10시입니다.",
                    "sourceUrl": "https://fixture.invalid/notices/midterm-2026-2",
                },
                {
                    "id": "notice-assignment",
                    "externalId": "assignment-deadline-2026-2",
                    "title": "과제 제출 일정 공지",
                    "courseName": "학사공지",
                    "publishedAt": "2026-08-18T09:00:00+09:00",
                    "content": "과제 제출 마감은 2026년 9월 13일입니다.",
                    "sourceUrl": "https://fixture.invalid/notices/assignment-deadline-2026-2",
                },
            ]
        )
    return notices


def _fixture_todos(*, include_robust: bool = False) -> list[dict[str, Any]]:
    """조회·마감·충돌·CRUD 후조건을 모두 검증할 Todo snapshot."""

    todos = [
        {
            "id": "todo-os",
            "title": "운영체제 과제",
            "subject": "운영체제",
            "dueAt": "2026-09-09T23:59:59+09:00",
            "startsAt": "2026-09-09T10:00:00+09:00",
            "endsAt": "2026-09-09T11:00:00+09:00",
            "completed": False,
            "important": False,
            "inLibrary": False,
            "type": "TODO",
        },
        {
            "id": "todo-review",
            "title": "과제 복습",
            "subject": "운영체제",
            "dueAt": "2026-09-10T23:59:59+09:00",
            "startsAt": None,
            "endsAt": None,
            "completed": False,
            "important": False,
            "inLibrary": True,
            "type": "TODO",
        },
        {
            "id": "todo-review-2",
            "title": "과제 복습",
            "subject": "자료구조",
            "dueAt": "2026-09-12T23:59:59+09:00",
            "startsAt": None,
            "endsAt": None,
            "completed": False,
            "important": False,
            "inLibrary": True,
            "type": "TODO",
        },
        {
            "id": "todo-meeting",
            "title": "회의 준비",
            "subject": "개인",
            "dueAt": "2026-09-11T23:59:59+09:00",
            "startsAt": "2026-09-11T15:00:00+09:00",
            "endsAt": "2026-09-11T16:00:00+09:00",
            "completed": False,
            "important": False,
            "inLibrary": False,
            "type": "TODO",
        },
        {
            "id": "todo-review-done",
            "title": "과제 복습 완료",
            "subject": "운영체제",
            "dueAt": "2026-09-05T23:59:59+09:00",
            "startsAt": None,
            "endsAt": None,
            "completed": True,
            "important": False,
            "inLibrary": True,
            "type": "TODO",
        },
    ]
    if include_robust:
        # Robust challenge는 질문에 등장하는 기존 상태도 검증해야 하므로
        # 시간표 배치·다음 주·과목별 Todo를 별도 fixture profile에 추가한다.
        todos.extend(
            [
                {
                    "id": "todo-review-scheduled",
                    "title": "과제 복습",
                    "subject": "운영체제",
                    "dueAt": "2026-09-10T23:59:59+09:00",
                    "startsAt": "2026-09-10T13:00:00+09:00",
                    "endsAt": "2026-09-10T14:00:00+09:00",
                    "completed": False,
                    "important": False,
                    "inLibrary": False,
                    "type": "TODO",
                },
                {
                    "id": "todo-next-week",
                    "title": "다음 주 과제",
                    "subject": "운영체제",
                    "dueAt": "2026-09-18T23:59:59+09:00",
                    "startsAt": None,
                    "endsAt": None,
                    "completed": False,
                    "important": False,
                    "inLibrary": True,
                    "type": "TODO",
                },
                {
                    "id": "todo-enroll",
                    "title": "수강신청 확인",
                    "subject": "학사공지",
                    "dueAt": "2026-09-11T23:59:59+09:00",
                    "startsAt": None,
                    "endsAt": None,
                    "completed": False,
                    "important": False,
                    "inLibrary": True,
                    "type": "TODO",
                },
                {
                    "id": "todo-svp",
                    "title": "폭력예방교육 이수",
                    "subject": "학부생 의무교육",
                    "dueAt": "2026-09-30T23:59:59+09:00",
                    "startsAt": None,
                    "endsAt": None,
                    "completed": False,
                    "important": False,
                    "inLibrary": True,
                    "type": "TODO",
                },
            ]
        )
    return todos


class FixtureBackendClient:
    """BackendClient 공개 메서드만 구현한 격리형 in-memory double."""

    def __init__(self, *, fixture_profile: str = "base") -> None:
        if fixture_profile not in {"base", "outcome", "robust"}:
            raise ValueError(f"unknown fixture profile: {fixture_profile}")
        self.fixture_profile = fixture_profile
        self.notices = _fixture_notices(include_extended=fixture_profile in {"outcome", "robust"})
        self.todos = {
            item["id"]: item
            for item in _fixture_todos(include_robust=fixture_profile == "robust")
        }
        self.next_id = 1
        self.calls: list[dict[str, Any]] = []

    def _record(self, tool: str, **payload: Any) -> None:
        self.calls.append({"tool": tool, **payload})
        LOGGER.info("fixture-backend tool=%s payload=%s", tool, payload)

    async def get_notice_list(self, cookie: str) -> dict[str, Any]:
        self._record("academic_list")
        return {"notices": copy.deepcopy(self.notices), "lastSyncedAt": "2026-09-07T08:00:00+09:00"}

    async def search_notices(self, cookie: str, query: str, **kwargs: Any) -> dict[str, Any]:
        self._record("academic_search", query=query)
        tokens = [token.casefold() for token in str(query or "").split() if token]
        matches = [
            notice for notice in self.notices
            if all(token in f"{notice['title']} {notice['courseName']} {notice['content']}".casefold() for token in tokens)
        ]
        return {"notices": copy.deepcopy(matches[: int(kwargs.get("top_k", 6))]), "query": query}

    async def get_notice_detail(self, cookie: str, notice_id: str | None = None, external_id: str | None = None) -> dict[str, Any]:
        self._record("academic_detail", noticeId=notice_id, externalId=external_id)
        target = str(notice_id or external_id or "")
        for notice in self.notices:
            if target in {str(notice.get("id")), str(notice.get("externalId"))}:
                return copy.deepcopy(notice)
        raise RuntimeError("NOTICE_NOT_FOUND")

    async def get_planner_items(
        self,
        cookie: str,
        planner_range: PlannerRange,
        *,
        include_completed: bool = True,
        course_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        self._record("planner_query", fromDate=planner_range.start.isoformat(), toDate=planner_range.end.isoformat())
        def in_range(item: dict[str, Any]) -> bool:
            value = item.get("startsAt") or item.get("scheduledDate") or item.get("dueAt")
            if not value:
                return False
            point = _dt(value)
            return planner_range.start <= point <= planner_range.end

        def visible(item: dict[str, Any]) -> bool:
            return include_completed or not item.get("completed")

        source = [copy.deepcopy(item) for item in self.todos.values() if visible(item) and in_range(item)]
        scheduled = [
            item for item in source
            if (item.get("startsAt") or item.get("scheduledDate")) and not item.get("inLibrary")
        ]
        library = [
            item for item in source
            if item.get("inLibrary") or not (item.get("startsAt") or item.get("scheduledDate"))
        ]
        return {
            "from": planner_range.start.isoformat(),
            "to": planner_range.end.isoformat(),
            "scheduled": scheduled,
            "library": library,
        }

    async def get_todo_candidates(self, cookie: str) -> list[dict[str, Any]]:
        self._record("todo_resolve")
        return [copy.deepcopy(item) for item in self.todos.values()]

    async def create_todo(self, cookie: str, payload: dict[str, Any]) -> dict[str, Any]:
        item_id = f"todo-created-{self.next_id}"
        self.next_id += 1
        item = {
            "id": item_id,
            "title": payload.get("title") or "제목 없는 Todo",
            "subject": payload.get("subject") or "미분류",
            "dueAt": payload.get("dueDate") or payload.get("endsAt"),
            "allDay": payload.get("allDay") if payload.get("allDay") is not None else True,
            "startsAt": None,
            "endsAt": payload.get("endsAt"),
            "completed": bool(payload.get("completed", False)),
            "important": bool(payload.get("important", False)),
            "inLibrary": True,
            "type": "TODO",
        }
        self.todos[item_id] = item
        self._record("todo_mutation", operation="create", id=item_id)
        return copy.deepcopy(item)

    async def update_todo(self, cookie: str, todo_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if todo_id not in self.todos:
            raise RuntimeError("TODO_NOT_FOUND")
        item = self.todos[todo_id]
        for key, value in payload.items():
            if key == "dueDate":
                item["dueAt"] = value
            elif key in {"title", "subject", "completed", "important", "color", "folderId", "endsAt", "allDay"}:
                item[key] = value
        self._record("todo_mutation", operation="update", id=todo_id)
        return copy.deepcopy(item)

    async def delete_todo(self, cookie: str, todo_id: str) -> dict[str, Any]:
        if todo_id not in self.todos:
            raise RuntimeError("TODO_NOT_FOUND")
        del self.todos[todo_id]
        self._record("todo_mutation", operation="delete", id=todo_id)
        return {"id": todo_id, "deleted": True}

    async def mutate_schedule(self, cookie: str, todo_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if todo_id not in self.todos:
            raise RuntimeError("TODO_NOT_FOUND")
        item = self.todos[todo_id]
        operation = payload.get("operation")
        if operation in {"place", "move"}:
            target_date = str(payload.get("date") or (item.get("startsAt") or item.get("dueAt"))[:10])
            if payload.get("start"):
                start = str(payload["start"])
                if "T" in start:
                    start_dt = _dt(start)
                else:
                    start_dt = _dt(f"{target_date}T{start}:00+09:00")
                duration = int(payload.get("duration") or 60)
                item["startsAt"] = start_dt.isoformat()
                item["endsAt"] = (start_dt + timedelta(minutes=duration)).isoformat()
            else:
                item["startsAt"] = None
                item["endsAt"] = None
            item["scheduledDate"] = target_date
            item["inLibrary"] = False
        elif operation == "resize":
            start_dt = _dt(item.get("startsAt") or item.get("dueAt"))
            item["endsAt"] = (start_dt + timedelta(minutes=int(payload.get("duration") or 60))).isoformat()
        elif operation == "remove":
            item["startsAt"] = None
            item["endsAt"] = None
            item["inLibrary"] = True
        self._record("schedule_mutation", operation=operation, id=todo_id)
        return copy.deepcopy(item)


@dataclass(frozen=True)
class FixtureCase:
    """질의와 검증할 최종 사실을 함께 정의한다."""

    case_id: str
    query: str
    kind: str
    expected_intent: str
    expected_tools: tuple[str, ...] = ()
    expected_ids: tuple[str, ...] = ()
    expected_notice_id: str | None = None
    expected_post: dict[str, Any] = field(default_factory=dict)
    hitl_replies: tuple[str, ...] = ()
    # Some inputs are intentionally rejected before a write (for example a
    # 45-minute timetable duration). The E2E oracle can assert that safe
    # clarification instead of treating the absence of a mutation as failure.
    expected_status: str | None = None
    expected_missing_fields: tuple[str, ...] = ()


FIXTURE_CASES: tuple[FixtureCase, ...] = (
    FixtureCase("E01", "이번 주 시간표와 Todo 보여줘", "planner", "composite_read", ("planner_query",), ("todo-os", "todo-meeting", "todo-review", "todo-review-2")),
    FixtureCase("E02", "이번 주 공지와 시간표, 미배치 Todo를 한 번에 보여줘", "composite", "composite_read", ("academic_list", "planner_query"), ("todo-review", "todo-review-2")),
    FixtureCase("E03", "공지 목록만 보여줘", "notice_list", "notice_list", ("academic_list",), ("notice-svp", "notice-enroll", "notice-scholarship")),
    FixtureCase("E04", "장학금 관련 공지 내용을 요약해줘", "notice_search", "notice_search", ("academic_search",), ("notice-scholarship",)),
    FixtureCase("E05", "폭력예방교육 공지의 이수 기한과 이수 방법을 알려줘", "notice_detail", "notice_detail", ("academic_search", "academic_detail"), expected_notice_id="notice-svp", hitl_replies=("1번",)),
    FixtureCase("E06", "수강신청 공지 원문을 자세히 보여줘", "notice_detail", "notice_detail", ("academic_search", "academic_detail"), expected_notice_id="notice-enroll", hitl_replies=("1번",)),
    FixtureCase("E07", "내가 해야 할 일을 마감 순서대로 보여줘", "deadline", "deadline_summary", ("planner_query", "deadline_summary"), ("todo-os", "todo-review", "todo-review-2", "todo-meeting")),
    FixtureCase("E08", "9월 1일부터 9월 12일까지 운영체제 과제 마감 순서로 보여줘", "deadline", "deadline_summary", ("planner_query", "deadline_summary"), ("todo-os", "todo-review", "todo-review-done")),
    FixtureCase("E09", "이번 주 시간표에서 일정이 겹치는지 확인해줘", "analysis", "schedule_analysis", ("planner_query", "schedule_analysis")),
    FixtureCase("E10", "이번 주 시간표에서 충돌과 빈 시간도 알려줘", "analysis", "schedule_analysis", ("planner_query", "schedule_analysis")),
    FixtureCase("E11", "이번 주 운영체제 관련 일정만 보여줘", "planner", "planner_list", ("planner_query",), ("todo-os", "todo-review")),
    FixtureCase("E12", "이번 주 미배치 Todo만 보여줘", "planner", "planner_list", ("planner_query",), ("todo-review", "todo-review-2")),
    FixtureCase("E13", "이번 주 완료하지 않은 Todo만 보여줘", "planner", "planner_list", ("planner_query",), ("todo-os", "todo-meeting", "todo-review", "todo-review-2")),
    FixtureCase("E14", "9월 9일 운영체제 과제 일정 보여줘", "planner", "planner_list", ("planner_query",), ("todo-os",)),
    FixtureCase("E15", "공지와 운영체제 일정 같이 확인해줘", "composite", "composite_read", ("academic_list", "planner_query"), ("todo-os", "todo-review")),
    FixtureCase("E16", "과제 복습 제목을 복습 제출로 바꿔줘", "update", "todo_update", ("todo_resolve", "todo_mutation"), expected_post={"id": "todo-review", "title": "복습 제출"}, hitl_replies=("1번", "제목을 복습 제출로 바꿔줘", "승인")),
    FixtureCase("E17", "운영체제 과제 색상을 파란색으로 바꿔줘", "update", "todo_update", ("todo_resolve", "todo_mutation"), expected_post={"id": "todo-os", "color": "파란색"}, hitl_replies=("1번", "색상을 파란색으로 바꿔줘", "승인")),
    FixtureCase("E18", "과제 복습을 9월 11일로 미뤄줘", "move", "schedule_mutation", ("todo_resolve", "schedule_mutation"), expected_post={"id": "todo-review", "date": "2026-09-11"}, hitl_replies=("1번", "날짜를 9월 11일로 바꿔줘", "승인")),
    FixtureCase("E19", "회의 준비 Todo 삭제해줘", "delete", "todo_delete", ("todo_resolve", "todo_mutation"), expected_post={"deleted": "todo-meeting"}, hitl_replies=("1번", "승인")),
    FixtureCase("E20", "운영체제 과제를 다음 주 월요일 오전 9시로 옮겨줘", "move", "schedule_mutation", ("todo_resolve", "schedule_mutation"), expected_post={"id": "todo-os", "startsAt": "2026-09-14T09:00"}, hitl_replies=("1번", "승인")),
    FixtureCase("E21", "과제 복습 시간을 30분으로 줄여줘", "resize", "schedule_mutation", ("todo_resolve", "schedule_mutation"), expected_post={"id": "todo-review", "duration": 30}, hitl_replies=("1번", "승인")),
    FixtureCase("E22", "내일 오전 10시에 회의 준비를 60분 일정으로 추가해줘", "create", "todo_create", ("todo_mutation", "schedule_mutation"), expected_post={"title": "회의 준비", "date": "2026-09-08", "start": "10:00", "duration": 60}, hitl_replies=("승인",)),
    FixtureCase("E23", "모레 오후 8시에 팀플 회의를 45분 등록해줘", "create", "todo_create", ("todo_mutation", "schedule_mutation"), expected_status="needs_input", expected_missing_fields=("duration",)),
    FixtureCase("E24", "9월 12일 밤 11시 30분에 발표 리허설 30분 추가해줘", "create", "todo_create", ("todo_mutation", "schedule_mutation"), expected_post={"title": "발표 리허설", "date": "2026-09-12", "start": "23:30", "duration": 30}, hitl_replies=("승인",)),
    FixtureCase("E25", "이번 주 금요일 오전 10시부터 정오까지 시험 복습 블록 추가해줘", "create", "todo_create", ("todo_mutation", "schedule_mutation"), expected_post={"title": "시험 복습 블록", "date": "2026-09-11", "start": "10:00", "duration": 120}, hitl_replies=("승인",)),
    FixtureCase("E26", "시간표에 있는 과제 복습을 내일 오전 10시로 옮겨줘", "move", "schedule_mutation", ("todo_resolve", "schedule_mutation"), expected_post={"id": "todo-review", "startsAt": "2026-09-08T10:00"}, hitl_replies=("1번", "승인")),
    FixtureCase("E27", "과제 복습 일정 시간을 45분으로 늘려줘", "resize", "schedule_mutation", ("todo_resolve", "schedule_mutation"), expected_status="needs_input", expected_missing_fields=("duration",)),
    FixtureCase("E28", "공지 본문 자세히 읽어줘", "clarify", "notice_detail", ("academic_search", "academic_detail"), hitl_replies=("폭력예방교육", "1번")),
    FixtureCase("E29", "운영체제 과제를 삭제하지 말고 보관함으로 옮겨줘", "unsupported", "unsupported", (), hitl_replies=()),
    FixtureCase("E30", "다음 주 화요일 오전 9시 30분부터 운영체제 과제 복습을 90분으로 시간표에 추가해줘", "create", "todo_create", ("todo_mutation", "schedule_mutation"), expected_post={"title": "운영체제 과제 복습", "date": "2026-09-15", "start": "09:30", "duration": 90}, hitl_replies=("승인",)),
)


def _reply_for(case: FixtureCase, interrupt_type: str, step: int) -> str:
    """평가용으로만 HITL을 자동 승인·선택한다."""

    if interrupt_type == "approval":
        return "승인"
    if interrupt_type in {"todo_selection", "notice_selection"}:
        return "1번"
    if case.kind == "clarify":
        return "폭력예방교육"
    if case.kind == "move":
        return "60분"
    return "이번 주"


async def _drive_case(case: FixtureCase, *, router, repeat: int) -> dict[str, Any]:
    """그래프를 끝까지 구동하고 interrupt는 fixture reply로 재개한다."""

    client = FixtureBackendClient()
    saver = MemorySaver()
    thread_id = f"fixture-{case.case_id}-{repeat}-{uuid.uuid4().hex[:8]}"
    question = case.query
    resume: Any | None = None
    steps: list[dict[str, Any]] = []
    response: AgentResponse | None = None
    for step in range(8):
        response = await run_agent(
            question,
            FIXTURE_COOKIE,
            client,
            router=router,
            checkpointer=saver,
            thread_id=thread_id,
            resume=resume,
            now=REFERENCE_NOW,
            message_id=f"{thread_id}-{step}",
        )
        steps.append({"step": step, "status": response.status, "intent": response.intent.value, "metadata": response.metadata})
        if response.status not in {"needs_input", "awaiting_approval"}:
            break
        if (
            case.expected_status
            and response.status == case.expected_status
            and set(case.expected_missing_fields).issubset(
                set(response.metadata.get("missingFields") or [])
            )
        ):
            break
        selection_type = response.metadata.get("selectionType")
        if selection_type == "todo":
            interrupt_type = "todo_selection"
        elif selection_type == "notice":
            interrupt_type = "notice_selection"
        else:
            interrupt_type = str("approval" if response.status == "awaiting_approval" else "fields")
        answer = _reply_for(case, interrupt_type, step)
        question, resume = answer, answer
    assert response is not None
    return {"response": response, "client": client, "steps": steps, "calls": client.calls}


def _item_ids(data: Any) -> set[str]:
    items: list[dict[str, Any]] = []
    if isinstance(data, dict):
        if isinstance(data.get("notices"), list):
            items.extend(item for item in data["notices"] if isinstance(item, dict))
        for key in ("scheduled", "library", "items"):
            if isinstance(data.get(key), list):
                items.extend(item for item in data[key] if isinstance(item, dict))
        if isinstance(data.get("planner"), dict):
            return _item_ids(data["planner"])
    return {str(item.get("id")) for item in items if item.get("id")}


def _find_all_items(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, dict):
        if isinstance(data.get("planner"), dict):
            return _find_all_items(data["planner"])
        items: list[dict[str, Any]] = []
        for key in ("scheduled", "library", "items"):
            items.extend(item for item in data.get(key, []) if isinstance(item, dict))
        return items
    return []


def _evaluate_case(case: FixtureCase, result: dict[str, Any]) -> tuple[bool, list[str], dict[str, Any]]:
    response: AgentResponse = result["response"]
    client: FixtureBackendClient = result["client"]
    failures: list[str] = []
    observed: dict[str, Any] = {"status": response.status, "intent": response.intent.value, "answer": response.answer}
    if case.expected_status:
        if response.status != case.expected_status:
            failures.append(f"response_status:{response.status}!={case.expected_status}")
        missing_fields = set(response.metadata.get("missingFields") or [])
        for field in case.expected_missing_fields:
            if field not in missing_fields:
                failures.append(f"missing_field:{field}")
        observed["expectedSafeRejection"] = not failures
        return not failures, failures, observed
    if case.kind == "unsupported":
        passed = response.status in {"error", "completed"} and response.intent.value in {"unsupported", case.expected_intent}
        if not passed:
            failures.append("unsupported_request_not_blocked")
        return passed, failures, observed

    if response.status != "completed":
        failures.append(f"response_status:{response.status}")
    if response.intent.value != case.expected_intent:
        failures.append(f"intent:{response.intent.value}!={case.expected_intent}")
    calls = set(response.metadata.get("toolCalls", []))
    calls.update(str(item.get("tool")) for item in result.get("calls", []) if item.get("tool"))
    observed["toolCalls"] = sorted(calls)
    if case.expected_tools and not set(case.expected_tools).issubset(calls):
        failures.append(f"tools_missing:{sorted(set(case.expected_tools) - calls)}")

    data = response.data
    if case.kind in {"planner", "composite"} and case.expected_ids:
        actual = _item_ids(data)
        observed["itemIds"] = sorted(actual)
        expected = set(case.expected_ids)
        if actual != expected:
            failures.append(f"items_mismatch:missing={sorted(expected - actual)},extra={sorted(actual - expected)}")
    if case.kind == "notice_list":
        actual = _item_ids(data)
        observed["noticeIds"] = sorted(actual)
        expected = set(case.expected_ids)
        if actual != expected:
            failures.append(f"notices_mismatch:missing={sorted(expected - actual)},extra={sorted(actual - expected)}")
    if case.kind == "notice_search":
        actual = _item_ids(data)
        observed["noticeIds"] = sorted(actual)
        expected = set(case.expected_ids)
        if actual != expected:
            failures.append(f"search_mismatch:missing={sorted(expected - actual)},extra={sorted(actual - expected)}")
    if case.kind == "notice_detail":
        payload = data.get("notice", data) if isinstance(data, dict) else {}
        observed["noticeId"] = payload.get("id") if isinstance(payload, dict) else None
        if observed["noticeId"] != case.expected_notice_id:
            failures.append(f"detail:{observed['noticeId']}!={case.expected_notice_id}")
    if case.kind == "deadline":
        summary = data.get("deadlineSummary", {}) if isinstance(data, dict) else {}
        deadlines = summary.get("deadlines", []) if isinstance(summary, dict) else []
        actual = {str(item.get("id")) for item in deadlines if item.get("id")}
        observed["deadlineIds"] = sorted(actual)
        expected = set(case.expected_ids)
        if expected and actual != expected:
            failures.append(f"deadlines_mismatch:missing={sorted(expected - actual)},extra={sorted(actual - expected)}")
    if case.kind == "analysis":
        analysis = data.get("scheduleAnalysis", {}) if isinstance(data, dict) else {}
        observed["conflictCount"] = len(analysis.get("conflicts", [])) if isinstance(analysis, dict) else 0
        if not isinstance(analysis, dict):
            failures.append("analysis_missing")
    if case.expected_post:
        if "deleted" in case.expected_post:
            if case.expected_post["deleted"] in client.todos:
                failures.append("delete_not_persisted")
            observed["deleted"] = case.expected_post["deleted"] not in client.todos
        else:
            target_id = case.expected_post.get("id")
            if target_id is None:
                created = [item.get("id") for item in result.get("calls", []) if item.get("tool") == "todo_mutation" and item.get("operation") == "create" and item.get("id")]
                target_id = created[-1] if created else None
            candidates = [item for item in client.todos.values() if target_id is None or item.get("id") == target_id]
            target = candidates[0] if candidates else next((item for item in client.todos.values() if item.get("title") == case.expected_post.get("title")), None)
            observed["postItem"] = copy.deepcopy(target)
            if target is None:
                failures.append("mutation_target_missing")
            else:
                expected = case.expected_post
                if expected.get("title") and target.get("title") != expected["title"]:
                    failures.append("title_not_persisted")
                if expected.get("color") and target.get("color") != expected["color"]:
                    failures.append("color_not_persisted")
                if expected.get("dueAt") and not str(target.get("dueAt", "")).startswith(expected["dueAt"]):
                    failures.append("date_not_persisted")
                if expected.get("startsAt") and not str(target.get("startsAt", "")).startswith(expected["startsAt"]):
                    failures.append("start_not_persisted")
                if expected.get("duration"):
                    start = _dt(target.get("startsAt") or target.get("dueAt"))
                    end = _dt(target.get("endsAt"))
                    if start is None or end is None:
                        failures.append("duration_not_persisted")
                    elif int((end - start).total_seconds() / 60) != expected["duration"]:
                        failures.append("duration_not_persisted")
                if expected.get("date") and not str(target.get("startsAt", "")).startswith(expected["date"]):
                    failures.append("create_date_not_persisted")
    return not failures, failures, observed


async def _run(repeat: int, *, json_out: Path, markdown_out: Path, case_ids: set[str] | None = None) -> int:
    settings = Settings()
    router = create_question_router(settings)
    cases = tuple(case for case in FIXTURE_CASES if not case_ids or case.case_id in case_ids)
    if not cases:
        raise SystemExit("--case에 해당하는 fixture 케이스가 없습니다.")
    all_results: list[dict[str, Any]] = []
    for run in range(1, repeat + 1):
        for case in cases:
            LOGGER.info("fixture-case stage=start case=%s run=%s question=%s", case.case_id, run, case.query)
            result = await _drive_case(case, router=router, repeat=run)
            passed, failures, observed = _evaluate_case(case, result)
            entry = {
                "caseId": case.case_id,
                "run": run,
                "question": case.query,
                "passed": passed,
                "failures": failures,
                "observed": observed,
                "steps": result["steps"],
                "calls": result["calls"],
            }
            all_results.append(entry)
            LOGGER.info("fixture-case stage=end case=%s run=%s result=%s failures=%s", case.case_id, run, "passed" if passed else "failed", failures)

    total = len(all_results)
    passed = sum(1 for item in all_results if item["passed"])
    mutation_results = [item for item in all_results if item["caseId"] >= "E16" and item["caseId"] != "E29"]
    mutation_passed = sum(1 for item in mutation_results if item["passed"])
    payload = {
        "suite": "FIXTURE-E2E-60",
        "referenceNow": REFERENCE_NOW.isoformat(),
        "cases": len(cases),
        "repeat": repeat,
        "totalRuns": total,
        "passed": passed,
        "successRate": round(passed / total * 100, 1) if total else 0,
        "mutationRuns": len(mutation_results),
        "mutationPassed": mutation_passed,
        "mutationSuccessRate": round(mutation_passed / len(mutation_results) * 100, 1) if mutation_results else 0,
        "scope": {
            "included": ["current LangGraph", "Tool-CRAG plan", "fixture read tools", "fixture CRUD/schedule mutation", "response facts", "post-write state"],
            "excluded": ["real Java database", "external eCampus latency", "production user data"],
        },
        "results": all_results,
    }
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    failures = [item for item in all_results if not item["passed"]]
    lines = [
        "# FIXTURE-E2E-60 Agent 평가",
        "",
        f"- 기준 시각: `{REFERENCE_NOW.isoformat()}`",
        f"- 실행: `{len(cases)}개 케이스 × {repeat}회 = {total}회`",
        "- 현재 LangGraph와 실제 도구 closure를 in-memory fixture backend에 연결",
        "- 읽기: fixture 데이터와 최종 응답 fact 비교",
        "- 쓰기: Todo CRUD/시간표 mutation 적용 후 fixture 상태 검증",
        "- 실제 Java DB/eCampus는 호출하지 않음. 따라서 mutation 수치는 ‘실제 저장 API 성공률’이 아니라 ‘도구 payload·post-write 상태 성공률’",
        "",
        "## 결과",
        "",
        f"- 전체 E2E: **{passed}/{total} ({payload['successRate']}%)**",
        f"- mutation 후조건: **{mutation_passed}/{len(mutation_results)} ({payload['mutationSuccessRate']}%)**",
        "",
        "## 실패 케이스",
        "",
        "| 케이스 | 실행 | 질문 | 실패 |",
        "|---|---:|---|---|",
    ]
    for item in failures:
        lines.append(f"| {item['caseId']} | {item['run']} | {item['question']} | {'; '.join(item['failures'])} |")
    lines.extend([
        "",
        "## 해석",
        "",
        "이 평가는 이전의 intent·slot·Tool-CRAG 계약 평가보다 실제에 가깝다. 다만 fixture client는 Java API 대신 같은 공개 client 메서드를 구현한 deterministic double이므로, 운영 DB 연결·인증·네트워크 오류까지 증명하지는 않는다.",
        "실제 백엔드 저장 성공률은 별도 test 계정 또는 test DB에 동일 케이스를 실행하고, 요청 전후 DB snapshot을 비교하는 통합 환경에서 측정해야 한다.",
    ])
    markdown_out.parent.mkdir(parents=True, exist_ok=True)
    markdown_out.write_text("\n".join(lines) + "\n")
    print(f"FIXTURE-E2E-60: {passed}/{total} ({payload['successRate']}%)")
    print(f"mutation-postcondition: {mutation_passed}/{len(mutation_results)} ({payload['mutationSuccessRate']}%)")
    print(f"json={json_out}")
    print(f"markdown={markdown_out}")
    return 0 if passed == total else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--case", action="append", default=[], help="특정 케이스만 실행 (반복 지정 가능)")
    parser.add_argument("--json-out", type=Path, default=AGENT_DIR / "evaluations/fixture-e2e-results.json")
    parser.add_argument("--markdown-out", type=Path, default=AGENT_DIR / "evaluations/fixture-e2e-report.md")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    return asyncio.run(_run(args.repeat, json_out=args.json_out, markdown_out=args.markdown_out, case_ids=set(args.case)))


if __name__ == "__main__":
    raise SystemExit(main())
