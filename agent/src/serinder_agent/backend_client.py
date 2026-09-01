"""Authenticated, read-only HTTP client for the existing Java backend."""

from __future__ import annotations

from typing import Any
from zoneinfo import ZoneInfo

import httpx

from .models import PlannerRange


class BackendError(RuntimeError):
    """Safe error abstraction that never stores or exposes a session Cookie."""

    def __init__(self, code: str, message: str, status_code: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class BackendClient:
    """Call only the Java read endpoints needed by the first Agent."""

    def __init__(
        self,
        base_url: str = "http://localhost:8080",
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=timeout_seconds,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    @staticmethod
    def _require_cookie(cookie: str) -> str:
        normalized = cookie.strip()
        if not normalized:
            raise BackendError("AUTH_REQUIRED", "로그인이 필요합니다.")
        return normalized

    async def _get_json(
        self,
        path: str,
        cookie: str,
        params: dict[str, str] | None = None,
    ) -> Any:
        session_cookie = self._require_cookie(cookie)
        try:
            response = await self._client.get(
                path,
                headers={"Cookie": session_cookie},
                params=params,
            )
        except httpx.TimeoutException as exc:
            raise BackendError("BACKEND_TIMEOUT", "백엔드 응답 시간이 초과되었습니다.") from exc
        except httpx.HTTPError as exc:
            raise BackendError("BACKEND_UNAVAILABLE", "백엔드에 연결하지 못했습니다.") from exc

        if response.status_code in (401, 403):
            raise BackendError("AUTH_REQUIRED", "로그인이 만료되었거나 권한이 없습니다.", response.status_code)
        if response.status_code >= 500:
            raise BackendError("BACKEND_ERROR", "백엔드에서 데이터를 가져오지 못했습니다.", response.status_code)
        if response.status_code >= 400:
            raise BackendError("BACKEND_REQUEST_ERROR", "백엔드 요청을 처리하지 못했습니다.", response.status_code)

        try:
            return response.json()
        except ValueError as exc:
            raise BackendError("INVALID_BACKEND_RESPONSE", "백엔드 응답 형식이 올바르지 않습니다.") from exc

    async def get_notice_list(self, cookie: str) -> dict[str, Any]:
        """Read the current user's persisted eCampus notice list."""

        result = await self._get_json("/api/ecampus/notices", cookie)
        if not isinstance(result, dict):
            raise BackendError("INVALID_BACKEND_RESPONSE", "공지 응답 형식이 올바르지 않습니다.")
        return result

    async def get_planner_items(
        self,
        cookie: str,
        planner_range: PlannerRange,
        include_completed: bool = True,
    ) -> dict[str, Any]:
        """Read scheduled calendar items and unscheduled library/Todo items."""

        query = {
            "from": planner_range.start.astimezone(ZoneInfo("UTC")).isoformat().replace("+00:00", "Z"),
            "to": planner_range.end.astimezone(ZoneInfo("UTC")).isoformat().replace("+00:00", "Z"),
            "includeCompleted": str(include_completed).lower(),
        }
        scheduled = await self._get_json("/api/calendar-items", cookie, query)
        library = await self._get_json("/api/calendar-items/library", cookie)

        if not isinstance(scheduled, list) or not isinstance(library, list):
            raise BackendError("INVALID_BACKEND_RESPONSE", "일정 응답 형식이 올바르지 않습니다.")
        return {
            "scheduled": scheduled,
            "library": library,
            "from": query["from"],
            "to": query["to"],
        }
