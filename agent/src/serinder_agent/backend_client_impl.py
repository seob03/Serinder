"""Authenticated HTTP boundary for the Agent tools.

The Agent never receives a user id. The browser session Cookie is bound to this
client instance and is forwarded only to the existing Java API endpoints.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import httpx

from .models import PlannerRange


SEOUL = ZoneInfo("Asia/Seoul")
UTC = ZoneInfo("UTC")
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
logger = logging.getLogger(__name__)


class BackendError(RuntimeError):
    """Safe error abstraction that never stores or exposes a session Cookie."""

    def __init__(self, code: str, message: str, status_code: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class BackendClient:
    """Call only authenticated Java endpoints owned by the current user."""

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

    async def _request_json(
        self,
        method: str,
        path: str,
        cookie: str,
        *,
        params: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        session_cookie = self._require_cookie(cookie)
        headers = {"Cookie": session_cookie}
        if method.upper() in MUTATING_METHODS:
            csrf_token = _cookie_value(session_cookie, "XSRF-TOKEN")
            if csrf_token:
                # Spring's CookieCsrfTokenRepository stores the token URL-encoded.
                headers["X-XSRF-TOKEN"] = unquote(csrf_token)
        try:
            response = await self._client.request(
                method,
                path,
                headers=headers,
                params=params,
                json=payload,
            )
        except httpx.TimeoutException as exc:
            raise BackendError("BACKEND_TIMEOUT", "백엔드 응답 시간이 초과되었습니다.") from exc
        except httpx.HTTPError as exc:
            raise BackendError("BACKEND_UNAVAILABLE", "백엔드에 연결하지 못했습니다.") from exc

        logger.info(
            "agent-backend-http stage=response method=%s path=%s statusCode=%s",
            method.upper(),
            path,
            response.status_code,
        )
        if response.status_code in (401, 403):
            raise BackendError("AUTH_REQUIRED", "로그인이 만료되었거나 권한이 없습니다.", response.status_code)
        if response.status_code == 404:
            raise BackendError("RESOURCE_NOT_FOUND", "요청한 자료를 찾지 못했습니다.", response.status_code)
        if response.status_code >= 500:
            raise BackendError("BACKEND_ERROR", "백엔드에서 데이터를 가져오지 못했습니다.", response.status_code)
        if response.status_code >= 400:
            raise BackendError("BACKEND_REQUEST_ERROR", "백엔드 요청을 처리하지 못했습니다.", response.status_code)
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise BackendError("INVALID_BACKEND_RESPONSE", "백엔드 응답 형식이 올바르지 않습니다.") from exc

    async def _get_json(
        self,
        path: str,
        cookie: str,
        params: dict[str, str] | None = None,
    ) -> Any:
        return await self._request_json("GET", path, cookie, params=params)

    async def _mutate_json(
        self,
        method: str,
        path: str,
        cookie: str,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        return await self._request_json(method, path, cookie, payload=payload)

    async def get_notice_list(self, cookie: str) -> dict[str, Any]:
        """Read the current user's persisted eCampus notice list."""

        result = await self._get_json("/api/ecampus/notices", cookie)
        if not isinstance(result, dict) or not isinstance(result.get("notices"), list):
            raise BackendError("INVALID_BACKEND_RESPONSE", "공지 응답 형식이 올바르지 않습니다.")
        return result

    async def search_notices(
        self,
        cookie: str,
        query: str,
        *,
        course_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        top_k: int = 6,
    ) -> dict[str, Any]:
        """Filter persisted notices while preserving evidence fields from Java."""

        if not query or not query.strip():
            raise BackendError("INVALID_QUERY", "공지 검색어를 입력해 주세요.")
        source = await self.get_notice_list(cookie)
        tokens = [token.casefold() for token in query.split() if token.strip()]
        candidates = []
        for notice in source["notices"]:
            if course_id and str(notice.get("courseId")) != str(course_id):
                continue
            if not _in_date_range(notice.get("publishedAt"), date_from, date_to):
                continue
            haystack = " ".join(
                str(notice.get(key) or "")
                for key in ("title", "body", "courseName", "author")
            ).casefold()
            score = sum(1 for token in tokens if token in haystack)
            if score:
                candidates.append((score, notice))
        candidates.sort(key=lambda pair: (-pair[0], str(pair[1].get("publishedAt") or "")), reverse=False)
        return {
            "notices": [notice for _, notice in candidates[: max(1, min(top_k, 20))]],
            "lastSyncedAt": source.get("lastSyncedAt"),
            "query": query.strip(),
        }

    async def get_notice_detail(
        self,
        cookie: str,
        notice_id: str | None = None,
        external_id: str | None = None,
    ) -> dict[str, Any]:
        """Resolve one notice from the authenticated list; no arbitrary URL fetch."""

        target = (notice_id or external_id or "").strip()
        if not target:
            raise BackendError("NOTICE_TARGET_REQUIRED", "공지 식별자가 필요합니다.")
        source = await self.get_notice_list(cookie)
        for notice in source["notices"]:
            if str(notice.get("id")) == target or str(notice.get("externalId")) == target:
                return notice
        raise BackendError("NOTICE_NOT_FOUND", "해당 공지를 찾지 못했습니다.")

    async def get_course_context(
        self,
        cookie: str,
        *,
        course_id: str | None = None,
        course_name: str | None = None,
    ) -> dict[str, Any]:
        """Resolve one enrolled course and attach its persisted notices."""

        courses = await self._get_json("/api/courses", cookie)
        if not isinstance(courses, list):
            raise BackendError("INVALID_BACKEND_RESPONSE", "과목 응답 형식이 올바르지 않습니다.")
        matches = [
            course for course in courses
            if (course_id and str(course.get("id")) == str(course_id))
            or (course_name and str(course.get("name") or "").casefold() == course_name.strip().casefold())
        ]
        if not matches and course_name:
            needle = course_name.strip().casefold()
            matches = [course for course in courses if needle in str(course.get("name") or "").casefold()]
        if not matches:
            raise BackendError("COURSE_NOT_FOUND", "수강 중인 과목을 찾지 못했습니다.")
        if len(matches) > 1:
            raise BackendError("COURSE_AMBIGUOUS", "일치하는 과목이 여러 개입니다.")
        course = matches[0]
        notices = await self.get_notice_list(cookie)
        course_key = str(course.get("id"))
        course_notices = [notice for notice in notices["notices"] if str(notice.get("courseId")) == course_key]
        return {"course": course, "notices": course_notices}

    async def get_sync_status(self, cookie: str) -> dict[str, Any]:
        """Return freshness metadata without exposing session credentials."""

        source = await self.get_notice_list(cookie)
        return {"lastSyncedAt": source.get("lastSyncedAt"), "noticeCount": len(source["notices"])}

    async def get_planner_items(
        self,
        cookie: str,
        planner_range: PlannerRange,
        include_completed: bool = True,
        course_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Read scheduled calendar items and unscheduled library/Todo items."""

        query = {
            "from": planner_range.start.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "to": planner_range.end.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "includeCompleted": str(include_completed).lower(),
        }
        if course_ids:
            query["courseIds"] = ",".join(course_ids)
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

    async def get_todo_candidates(self, cookie: str) -> dict[str, Any]:
        """Read every personal Todo for the update/delete candidate resolver."""

        result = await self._get_json("/api/todos/all", cookie)
        if not isinstance(result, list):
            raise BackendError("INVALID_BACKEND_RESPONSE", "Todo 응답 형식이 올바르지 않습니다.")
        return {"items": result}

    async def create_todo(self, cookie: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Create a scheduled Todo or an unscheduled library Todo."""

        title = str(payload.get("title") or "").strip()
        if not title:
            raise BackendError("FIELD_REQUIRED", "Todo 제목이 필요합니다.")
        due_date = payload.get("dueDate", payload.get("dueAt"))
        body = _todo_payload(payload, title=title)
        path = "/api/todos" if due_date else "/api/todos/library"
        result = await self._mutate_json("POST", path, cookie, body)
        if not isinstance(result, dict):
            raise BackendError("INVALID_BACKEND_RESPONSE", "Todo 저장 응답 형식이 올바르지 않습니다.")
        return result

    async def update_todo(self, cookie: str, todo_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        target = str(todo_id or "").strip()
        if not target:
            raise BackendError("FIELD_REQUIRED", "Todo 식별자가 필요합니다.")
        body = _todo_payload(payload, include_title=False)
        result = await self._mutate_json("PATCH", f"/api/todos/{target}", cookie, body)
        if not isinstance(result, dict):
            raise BackendError("INVALID_BACKEND_RESPONSE", "Todo 수정 응답 형식이 올바르지 않습니다.")
        return result

    async def delete_todo(self, cookie: str, todo_id: str) -> dict[str, Any]:
        target = str(todo_id or "").strip()
        if not target:
            raise BackendError("FIELD_REQUIRED", "Todo 식별자가 필요합니다.")
        await self._mutate_json("DELETE", f"/api/todos/{target}", cookie)
        return {"id": target, "deleted": True}

    async def mutate_schedule(self, cookie: str, todo_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        target = str(todo_id or "").strip()
        if not target:
            raise BackendError("FIELD_REQUIRED", "Todo 식별자가 필요합니다.")
        operation = str(payload.get("operation") or "place")
        if operation == "remove":
            result = await self._mutate_json(
                "PATCH",
                f"/api/calendar-items/PERSONAL_TODO/{target}/placement",
                cookie,
                {"scheduledDate": None, "folderId": None, "displayOrder": int(payload.get("displayOrder", 0))},
            )
        elif payload.get("start"):
            start = _parse_datetime(payload["start"])
            duration = int(payload.get("duration") or 60)
            end = start + timedelta(minutes=duration)
            result = await self._mutate_json(
                "PATCH",
                f"/api/calendar-items/PERSONAL_TODO/{target}/schedule",
                cookie,
                {"plannedStartAt": _iso_utc(start), "plannedEndAt": _iso_utc(end)},
            )
        else:
            result = await self._mutate_json(
                "PATCH",
                f"/api/calendar-items/PERSONAL_TODO/{target}/placement",
                cookie,
                {
                    "scheduledDate": payload.get("date"),
                    "folderId": payload.get("folderId"),
                    "displayOrder": int(payload.get("displayOrder", 0)),
                },
            )
        if not isinstance(result, dict):
            raise BackendError("INVALID_BACKEND_RESPONSE", "시간표 저장 응답 형식이 올바르지 않습니다.")
        return result


def _cookie_value(cookie: str, name: str) -> str | None:
    """Read one cookie pair without exposing the value to logs."""

    for part in cookie.split(";"):
        key, separator, value = part.strip().partition("=")
        if separator and key.casefold() == name.casefold():
            return value.strip()
    return None


def _todo_payload(payload: dict[str, Any], *, title: str | None = None, include_title: bool = True) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if include_title and title is not None:
        body["title"] = title
    elif include_title and payload.get("title") is not None:
        body["title"] = str(payload["title"]).strip()
    for key in ("subject", "dueAt", "endsAt", "allDay", "color", "important", "folderId", "completed"):
        if key in payload:
            body[key] = payload[key]
    if "dueDate" in payload:
        body["dueAt"] = payload["dueDate"]
    if include_title and "allDay" not in body:
        body["allDay"] = True
    return body


def _parse_datetime(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=SEOUL)
    return parsed


def _iso_utc(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _in_date_range(value: Any, date_from: str | None, date_to: str | None) -> bool:
    if not date_from and not date_to:
        return True
    if not value:
        return False
    try:
        current = _parse_datetime(str(value))
    except ValueError:
        return False
    if date_from and current < _parse_datetime(date_from):
        return False
    if date_to and current > _parse_datetime(date_to):
        return False
    return True
