"""v4가 기존 인증 BackendClient를 일관된 모양으로 호출하는 경계."""

from __future__ import annotations

from typing import Any

from pydantic import Field, StrictInt

from .models import StrictModel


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
