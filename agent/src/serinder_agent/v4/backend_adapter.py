"""v4가 기존 인증 BackendClient를 일관된 모양으로 호출하는 경계."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import Field, StrictInt

from .models import StrictModel
from ..models import PlannerRange


class AdapterResult(StrictModel):
    """백엔드 값과 실제 HTTP 읽기 횟수를 함께 반환한다."""

    data: Any
    physical_reads: StrictInt = Field(ge=0)


class BackendAdapter:
    """인증 쿠키를 실행 컨텍스트에만 묶고 v4 read에는 노출하지 않는다."""

    def __init__(self, client: Any, cookie: str):
        self._client = client
        self._cookie = cookie

    async def get_planner_items(self, planner_range: Any, **kwargs: Any) -> AdapterResult:
        data = await self._client.get_planner_items(
            self._cookie,
            planner_range,
            **kwargs,
        )
        # 기존 endpoint는 배치 목록과 보관함을 각각 한 번 읽는다.
        return AdapterResult(data=data, physical_reads=2)

    async def list_notices(self, **_kwargs: Any) -> AdapterResult:
        data = await self._client.get_notice_list(self._cookie)
        return AdapterResult(data=data, physical_reads=1)

    async def search_notices(self, **kwargs: Any) -> AdapterResult:
        data = await self._client.search_notices(self._cookie, **kwargs)
        return AdapterResult(data=data, physical_reads=1)

    async def notice_detail(self, **kwargs: Any) -> AdapterResult:
        data = await self._client.get_notice_detail(self._cookie, **kwargs)
        return AdapterResult(data=data, physical_reads=1)

    async def course_context(self, **kwargs: Any) -> AdapterResult:
        data = await self._client.get_course_context(self._cookie, **kwargs)
        # 과목과 공지 목록을 각각 읽는다.
        return AdapterResult(data=data, physical_reads=2)

    async def sync_status(self, **_kwargs: Any) -> AdapterResult:
        data = await self._client.get_sync_status(self._cookie)
        return AdapterResult(data=data, physical_reads=1)

    async def list_todo_candidates(self) -> AdapterResult:
        """수정·삭제 대상 탐색용 Todo 목록을 한 번 읽는다."""

        data = await self._client.get_todo_candidates(self._cookie)
        return AdapterResult(data=data, physical_reads=1)

    async def create_todo(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._client.create_todo(self._cookie, payload)

    async def update_todo(self, todo_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        backend_payload = dict(payload)
        if "date" in backend_payload:
            backend_payload["dueDate"] = backend_payload.pop("date")
        return await self._client.update_todo(self._cookie, todo_id, backend_payload)

    async def delete_todo(self, todo_id: str) -> dict[str, Any]:
        return await self._client.delete_todo(self._cookie, todo_id)

    async def mutate_schedule(self, todo_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._client.mutate_schedule(self._cookie, todo_id, payload)

    async def get_todo(self, todo_id: str) -> dict[str, Any] | None:
        result = await self._client.get_todo_candidates(self._cookie)
        items = result.get("items") if isinstance(result, dict) else None
        if not isinstance(items, list):
            return None
        base = next(
            (item for item in items if isinstance(item, dict) and str(item.get("id")) == str(todo_id)),
            None,
        )
        if base is None:
            return None

        # /api/todos/all은 배치 필드를 완전히 주지 않을 수 있으므로 같은 Todo의
        # calendar/library 표현을 합쳐 precondition과 readback을 검증한다.
        seoul = ZoneInfo("Asia/Seoul")
        day = _candidate_day(base) or datetime.now(seoul).date()
        planner = await self._client.get_planner_items(
            self._cookie,
            PlannerRange(
                start=datetime.combine(day, time.min, tzinfo=seoul),
                end=datetime.combine(day + timedelta(days=1), time.min, tzinfo=seoul),
            ),
            include_completed=True,
        )
        merged = dict(base)
        if isinstance(planner, dict):
            records = [
                *planner.get("scheduled", []),
                *planner.get("library", []),
            ]
            matching = next(
                (item for item in records if isinstance(item, dict) and str(item.get("id")) == str(todo_id)),
                None,
            )
            if matching is not None:
                merged.update(matching)
        return merged


def _candidate_day(raw: dict[str, Any]) -> date | None:
    value = raw.get("scheduledDate") or raw.get("plannedStartAt") or raw.get("originalStartsAt")
    if not value:
        return None
    try:
        if len(str(value)) == 10:
            return date.fromisoformat(str(value))
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(ZoneInfo("Asia/Seoul"))
        return parsed.date()
    except ValueError:
        return None
