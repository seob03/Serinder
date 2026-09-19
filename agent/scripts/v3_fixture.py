#!/usr/bin/env python3
"""v3 평가가 사용하는 결정론적 in-memory 백엔드 fixture."""

from __future__ import annotations

import copy
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


AGENT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = AGENT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from serinder_agent.models import PlannerRange  # noqa: E402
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
