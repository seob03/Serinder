"""Deterministic response formatting for the first Agent slice."""

from __future__ import annotations

from typing import Any

from .models import AgentIntent, AgentResponse


def format_agent_response(
    *,
    intent: AgentIntent,
    tool: str | None,
    data: Any = None,
    router_source: str = "fallback",
    error_code: str | None = None,
) -> AgentResponse:
    metadata: dict[str, Any] = {"routerSource": router_source}

    if error_code:
        metadata["errorCode"] = error_code
        if error_code == "AUTH_REQUIRED":
            answer = "로그인이 필요합니다."
        elif error_code == "BACKEND_TIMEOUT":
            answer = "백엔드 응답이 늦어 데이터를 가져오지 못했어요. 잠시 후 다시 시도해 주세요."
        else:
            answer = "백엔드 데이터를 가져오지 못했어요. 잠시 후 다시 시도해 주세요."
        return AgentResponse(intent=intent, tool=tool, answer=answer, data=None, metadata=metadata)

    if intent is AgentIntent.NOTICE_LIST:
        notices = data.get("notices", []) if isinstance(data, dict) else []
        metadata["noticeCount"] = len(notices) if isinstance(notices, list) else 0
        if metadata["noticeCount"] == 0:
            answer = "저장된 공지가 없습니다. 먼저 eCampus 동기화를 실행해 주세요."
        else:
            answer = f"저장된 공지 {metadata['noticeCount']}개를 가져왔어요."
        if isinstance(data, dict) and data.get("lastSyncedAt"):
            metadata["lastSyncedAt"] = data["lastSyncedAt"]
        return AgentResponse(intent=intent, tool=tool, answer=answer, data=data, metadata=metadata)

    if intent is AgentIntent.PLANNER_LIST:
        scheduled = data.get("scheduled", []) if isinstance(data, dict) else []
        library = data.get("library", []) if isinstance(data, dict) else []
        metadata["scheduledCount"] = len(scheduled) if isinstance(scheduled, list) else 0
        metadata["libraryCount"] = len(library) if isinstance(library, list) else 0
        if isinstance(data, dict):
            for key in ("from", "to"):
                if data.get(key):
                    metadata[key] = data[key]
        answer = (
            f"조회 기간 일정 {metadata['scheduledCount']}개와 "
            f"미배치 항목 {metadata['libraryCount']}개를 가져왔어요."
        )
        return AgentResponse(intent=intent, tool=tool, answer=answer, data=data, metadata=metadata)

    return AgentResponse(
        intent=AgentIntent.UNSUPPORTED,
        tool=None,
        answer="공지 조회 또는 시간표·일정·Todo 조회 질문으로 말해 주세요.",
        data=None,
        metadata=metadata,
    )
