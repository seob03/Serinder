"""Agent와 기존 Java API 사이의 인증된 HTTP 경계.

Agent는 사용자 id나 임의 URL을 받지 않는다. 생성 시 전달된 브라우저 session
Cookie를 기존 Java API endpoint에만 전달하고, 응답 오류는 ``BackendError``라는
안전한 코드로 바꿔 그래프가 사용자용 메시지를 선택할 수 있게 한다.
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
    """Cookie를 보관하지 않고 그래프가 처리할 오류 코드만 담는 예외."""

    def __init__(self, code: str, message: str, status_code: int | None = None):
        """사용자 메시지와 안전한 상태 코드만 예외 객체에 보관한다."""

        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class BackendClient:
    """현재 로그인 사용자의 Java endpoint만 호출하는 비동기 client."""

    def __init__(
        self,
        base_url: str = "http://localhost:8080",
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        """공통 base URL·timeout을 가진 비동기 HTTP client를 준비한다."""

        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=timeout_seconds,
            transport=transport,
        )

    async def aclose(self) -> None:
        """공유 httpx client를 닫아 연결과 이벤트 루프 자원을 정리한다."""

        await self._client.aclose()

    @staticmethod
    def _require_cookie(cookie: str) -> str:
        """모든 API 호출 전에 브라우저 인증 Cookie가 있는지 확인한다."""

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
        """Cookie·CSRF를 붙여 요청하고 HTTP/JSON 오류를 공통 예외로 바꾼다."""

        session_cookie = self._require_cookie(cookie)
        headers = {"Cookie": session_cookie}
        if method.upper() in MUTATING_METHODS:
            # Spring CSRF 토큰은 Cookie에서 읽어 헤더로도 보내야 쓰기가 허용된다.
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
        # 상태 코드를 구체적인 내부 코드로 바꿔 상위 그래프가 일관된 응답을
        # 만들도록 한다. 원본 응답 본문은 인증 정보가 섞일 수 있어 그대로 노출하지 않는다.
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
        """읽기 요청을 공통 JSON 경계로 전달한다."""

        return await self._request_json("GET", path, cookie, params=params)

    async def _mutate_json(
        self,
        method: str,
        path: str,
        cookie: str,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        """쓰기 요청을 공통 JSON 경계로 전달한다."""

        return await self._request_json(method, path, cookie, payload=payload)

    async def get_notice_list(self, cookie: str) -> dict[str, Any]:
        """현재 사용자에게 저장된 eCampus 공지 목록을 읽는다."""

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
        """Java가 준 근거 필드를 보존하며 저장 공지를 필터링한다."""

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
        """인증된 목록에서 공지 하나를 찾고 임의 URL fetch는 허용하지 않는다."""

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
        """수강 과목 하나를 찾고 저장된 해당 과목 공지를 붙인다."""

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
        """session credential 없이 공지 최신 시각과 개수를 반환한다."""

        source = await self.get_notice_list(cookie)
        return {"lastSyncedAt": source.get("lastSyncedAt"), "noticeCount": len(source["notices"])}

    async def get_planner_items(
        self,
        cookie: str,
        planner_range: PlannerRange,
        include_completed: bool = True,
        course_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """기간 내 시간표와 미배치 library Todo를 함께 읽는다."""

        query = {
            "from": planner_range.start.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "to": planner_range.end.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "includeCompleted": str(include_completed).lower(),
        }
        if course_ids:
            query["courseIds"] = ",".join(course_ids)
        # 두 collection은 프론트가 각각 다른 영역으로 보여주므로 한 envelope로
        # 묶어 반환한다.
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
        """수정·삭제 후보 resolver가 사용할 개인 Todo 전체를 읽는다."""

        result = await self._get_json("/api/todos/all", cookie)
        if not isinstance(result, list):
            raise BackendError("INVALID_BACKEND_RESPONSE", "Todo 응답 형식이 올바르지 않습니다.")
        return {"items": result}

    async def create_todo(self, cookie: str, payload: dict[str, Any]) -> dict[str, Any]:
        """마감일이 있으면 일정 Todo, 없으면 보관함 Todo를 생성한다."""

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
        """제목을 포함한 Todo PATCH 요청을 실행한다."""

        target = str(todo_id or "").strip()
        if not target:
            raise BackendError("FIELD_REQUIRED", "Todo 식별자가 필요합니다.")
        body = _todo_payload(payload, include_title=False)
        result = await self._mutate_json("PATCH", f"/api/todos/{target}", cookie, body)
        if not isinstance(result, dict):
            raise BackendError("INVALID_BACKEND_RESPONSE", "Todo 수정 응답 형식이 올바르지 않습니다.")
        return result

    async def delete_todo(self, cookie: str, todo_id: str) -> dict[str, Any]:
        """Todo를 삭제하고 그래프가 검증할 최소 결과를 반환한다."""

        target = str(todo_id or "").strip()
        if not target:
            raise BackendError("FIELD_REQUIRED", "Todo 식별자가 필요합니다.")
        await self._mutate_json("DELETE", f"/api/todos/{target}", cookie)
        return {"id": target, "deleted": True}

    async def mutate_schedule(self, cookie: str, todo_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Todo를 날짜 배치·시간표 일정으로 저장하거나 배치를 해제한다."""

        target = str(todo_id or "").strip()
        if not target:
            raise BackendError("FIELD_REQUIRED", "Todo 식별자가 필요합니다.")
        operation = str(payload.get("operation") or "place")
        if operation == "clear_time":
            result = await self._mutate_json(
                "PATCH",
                f"/api/calendar-items/PERSONAL_TODO/{target}/schedule",
                cookie,
                {"plannedStartAt": None, "plannedEndAt": None},
            )
        elif operation in {"remove", "move_to_library"}:
            result = await self._mutate_json(
                "PATCH",
                f"/api/calendar-items/PERSONAL_TODO/{target}/placement",
                cookie,
                {"scheduledDate": None, "folderId": None, "displayOrder": int(payload.get("displayOrder", 0))},
            )
        elif operation in {"place", "resize"} and not payload.get("start"):
            # A resize must preserve the existing start. Falling through to the
            # placement endpoint would silently clear a scheduled Todo.
            raise BackendError(
                "SCHEDULE_START_REQUIRED",
                "시간표 시간을 조정하려면 기존 시작 시각이 필요합니다.",
            )
        elif payload.get("start"):
            start = _parse_datetime(payload["start"])
            duration = int(payload.get("duration") or 60)
            _validate_schedule_duration(duration)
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
    """로그에 값을 남기지 않고 Cookie pair 하나를 읽는다."""

    for part in cookie.split(";"):
        key, separator, value = part.strip().partition("=")
        if separator and key.casefold() == name.casefold():
            return value.strip()
    return None


def _todo_payload(payload: dict[str, Any], *, title: str | None = None, include_title: bool = True) -> dict[str, Any]:
    """Agent slot을 Java Todo API가 기대하는 payload 키로 투영한다."""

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
    """백엔드 날짜 문자열을 서울 기준 aware datetime으로 읽는다."""

    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=SEOUL)
    return parsed


def _iso_utc(value: datetime) -> str:
    """쓰기 payload용 datetime을 UTC ISO 문자열로 직렬화한다."""

    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _validate_schedule_duration(duration: int) -> None:
    """Java 시간표 API와 같은 30분 단위 duration만 전송한다."""

    if duration < 30 or duration % 30 != 0:
        raise BackendError(
            "INVALID_DURATION",
            "시간표 소요 시간은 30분 단위로 입력해 주세요. 예: 30, 60, 90",
        )


def _in_date_range(value: Any, date_from: str | None, date_to: str | None) -> bool:
    """공지 publishedAt이 선택된 양끝 범위 안에 있는지 확인한다."""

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
