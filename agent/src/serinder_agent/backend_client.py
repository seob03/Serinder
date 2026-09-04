"""Agent가 사용하는 공개 백엔드 클라이언트 facade.

세부 HTTP 처리는 ``backend_client_impl.py``에 두고, 이 모듈은 기존 import
경로와 Todo 제목 수정 같은 공개 동작을 안정적으로 유지한다. 따라서 그래프와
도구는 인증·URL 세부사항 대신 이 클래스의 메서드만 호출하면 된다.
"""

from __future__ import annotations

from typing import Any

import logging

from . import backend_client_impl as _impl
from .backend_client_impl import BackendError


logger = logging.getLogger(__name__)


class BackendClient(_impl.BackendClient):
    """인증된 HTTP 경계를 유지하며 Todo 수정 payload를 보완하는 facade."""

    async def _request_json(
        self,
        method: str,
        path: str,
        cookie: str,
        *,
        params: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        """Facade 레이어에서도 요청 trace를 남긴 뒤 구현 client를 호출한다."""

        # Trace the endpoint and query shape, but never emit the session Cookie or payload values.
        logger.info(
            "agent-backend stage=request method=%s path=%s params=%s payloadKeys=%s csrfCookie=%s",
            method,
            path,
            _safe_log_params(params),
            sorted(payload) if payload else [],
            "present" if _cookie_has(cookie, "XSRF-TOKEN") and method.upper() in {"POST", "PUT", "PATCH", "DELETE"} else "not-required",
        )
        try:
            result = await super()._request_json(method, path, cookie, params=params, payload=payload)
        except BackendError as exc:
            logger.info(
                "agent-backend stage=response method=%s path=%s result=failed errorCode=%s statusCode=%s",
                method,
                path,
                exc.code,
                exc.status_code or "",
            )
            raise
        logger.info(
            "agent-backend stage=response method=%s path=%s result=success",
            method,
            path,
        )
        return result

    async def update_todo(self, cookie: str, todo_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Todo 수정에 제목을 포함해 Java API 형식으로 전달한다."""

        target = str(todo_id or "").strip()
        if not target:
            raise BackendError("FIELD_REQUIRED", "Todo 식별자가 필요합니다.")
        # The original helper omits title when include_title=False; updates may rename a Todo.
        body = _impl._todo_payload(payload, include_title=True)
        if "allDay" not in payload:
            body.pop("allDay", None)
        result = await self._mutate_json("PATCH", f"/api/todos/{target}", cookie, body)
        if not isinstance(result, dict):
            raise BackendError("INVALID_BACKEND_RESPONSE", "Todo 수정 응답 형식이 올바르지 않습니다.")
        return result


__all__ = ["BackendClient", "BackendError"]


def _safe_log_params(params: dict[str, str] | None) -> dict[str, str]:
    """로그에는 조회 파라미터만 남기고 토큰·비밀번호는 가린다."""

    if not params:
        return {}
    sensitive = {"token", "authtoken", "cookie", "authorization", "password", "secret"}
    result: dict[str, str] = {}
    for key, value in params.items():
        result[key] = "[REDACTED]" if key.casefold() in sensitive else str(value)[:240]
    return result


def _cookie_has(cookie: str, name: str) -> bool:
    """Cookie 문자열에 특정 이름이 있는지만 확인하고 값은 반환하지 않는다."""

    target = name.casefold()
    return any(
        separator and key.strip().casefold() == target
        for key, separator, _ in (part.partition("=") for part in cookie.split(";"))
    )
