"""Agent 실행 결과를 프론트엔드 응답 envelope로 변환.

도구는 원시 JSON을 반환하고 그래프는 여러 도구 결과를 모은다. 이 모듈은
그 차이를 숨기고 intent별 안내 문구, 개수, 오류, 근거, 승인 상태를 일정한
``AgentResponse`` 형태로 만든다. 답변 내용 자체를 LLM으로 다시 생성하지
않아 같은 입력이면 같은 포맷이 나온다.
"""

from __future__ import annotations

from typing import Any

from .models import AgentIntent, AgentResponse
from .utils import coerce_intent


def format_agent_response(
    *,
    intent: AgentIntent,
    tool: str | None,
    data: Any = None,
    router_source: str = "fallback",
    error_code: str | None = None,
) -> AgentResponse:
    """단일 도구의 결과를 기존 프론트엔드 계약에 맞춰 포맷한다."""

    # metadata에는 화면 표시와 디버깅에 필요한 provenance를 넣고, 원문 인증
    # 정보나 지나치게 큰 도구 payload는 넣지 않는다.
    metadata: dict[str, Any] = {"routerSource": router_source}

    if error_code:
        metadata["errorCode"] = error_code
        return AgentResponse(
            intent=intent,
            tool=tool,
            answer=_backend_error_answer(error_code),
            data=None,
            metadata=metadata,
            status="error",
        )

    if intent is AgentIntent.NOTICE_LIST:
        notices = data.get("notices", []) if isinstance(data, dict) else []
        metadata["noticeCount"] = len(notices) if isinstance(notices, list) else 0
        answer = (
            "저장된 공지가 없습니다. 먼저 eCampus 동기화를 실행해 주세요."
            if metadata["noticeCount"] == 0
            else f"저장된 공지 {metadata['noticeCount']}개를 가져왔어요."
        )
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


def format_state_response(state: dict[str, Any]) -> AgentResponse:
    """전체 그래프 상태를 intent별 응답과 검증 메타데이터로 압축한다."""

    intent = coerce_intent(state.get("intent"))
    source = state.get("router_source", "fallback")
    results = state.get("tool_results", {}) or {}
    errors = state.get("tool_errors", {}) or {}
    evidence = state.get("evidence", []) or []
    verification = state.get("verification") or {}
    metadata: dict[str, Any] = {
        "routerSource": source,
        "toolCalls": list(dict.fromkeys([*results.keys(), *errors.keys()])),
    }
    if state.get("hitl_reinterpret_source"):
        metadata["hitlReinterpretSource"] = state["hitl_reinterpret_source"]
    if errors:
        metadata["toolErrors"] = errors
    if verification:
        metadata["verification"] = verification

    # 승인 대기 후 거절된 쓰기는 도구를 다시 호출하지 않고 취소 응답으로 끝낸다.
    if state.get("approval_state") == "rejected":
        return AgentResponse(
            intent=intent,
            answer="변경을 취소했어요.",
            status="cancelled",
            metadata=metadata,
            evidence=evidence,
        )

    # 쓰기 결과가 있으면 각 호출의 성공 여부와 저장 검증 결과를 함께 보여준다.
    mutations = state.get("mutation_results", []) or []
    if mutations:
        passed = verification.get("status") == "passed"
        failed = [item for item in mutations if not item.get("ok")]
        metadata["mutationCount"] = len(mutations)
        if failed:
            metadata["mutationErrors"] = [item.get("errorCode") for item in failed]
        return AgentResponse(
            intent=intent,
            tool=_mutation_tool_name(mutations),
            answer="변경사항을 적용했어요." if passed else "일부 변경을 적용하지 못했어요.",
            data={"mutations": mutations, "verification": verification},
            metadata=metadata,
            status="completed" if passed else "error",
            evidence=evidence,
        )

    if not results and errors:
        code = next(iter(errors.values()))
        response = format_agent_response(
            intent=intent,
            tool=_legacy_tool_name(results, errors),
            router_source=source,
            error_code=code,
        )
        return response.model_copy(update={"metadata": {**response.metadata, **metadata}, "evidence": evidence})

    # 읽기 응답은 단일 도구인지 composite인지에 따라 화면용 data 구조를 유지한다.
    data = state.get("data")
    if intent in {AgentIntent.NOTICE_LIST, AgentIntent.PLANNER_LIST} and len(results) == 1:
        only_tool = next(iter(results))
        legacy = "get_notice_list" if only_tool == "academic_list" else "get_planner_items"
        response = format_agent_response(
            intent=intent,
            tool=legacy,
            data=data,
            router_source=source,
        )
        return response.model_copy(update={"metadata": {**response.metadata, **metadata}, "evidence": evidence})

    if intent is AgentIntent.NOTICE_SEARCH:
        notices = data.get("notices", []) if isinstance(data, dict) else []
        return AgentResponse(
            intent=intent,
            tool="academic_search",
            answer=f"공지 검색 결과 {len(notices)}개를 찾았어요.",
            data=data,
            metadata={**metadata, "noticeCount": len(notices)},
            evidence=evidence,
        )

    if intent is AgentIntent.NOTICE_DETAIL:
        # search와 detail을 함께 실행한 composite 결과는 ``notice`` 아래에
        # 상세 payload가 들어간다. 단일 detail 결과는 기존처럼 최상위 payload다.
        detail = _notice_detail_payload(data)
        title = detail.get("title") if isinstance(detail, dict) else None
        return AgentResponse(
            intent=intent,
            tool="academic_detail",
            answer=f"{title or '공지'} 원문을 확인했어요.",
            data=data,
            metadata=metadata,
            evidence=evidence,
        )

    if intent is AgentIntent.DEADLINE_SUMMARY:
        summary = results.get("deadline_summary") or {}
        count = summary.get("count", len(summary.get("deadlines", []))) if isinstance(summary, dict) else 0
        data = {
            "planner": results.get("planner_query", {}),
            "deadlineSummary": summary,
        }
        return AgentResponse(
            intent=intent,
            tool="deadline_summary",
            answer=f"마감 일정 {count}개를 정리했어요.",
            data=data,
            metadata={**metadata, "deadlineCount": count},
            evidence=evidence,
        )

    if intent is AgentIntent.SCHEDULE_ANALYSIS:
        analysis = results.get("schedule_analysis") or {}
        conflicts = analysis.get("conflicts", []) if isinstance(analysis, dict) else []
        free_slots = analysis.get("freeSlots", []) if isinstance(analysis, dict) else []
        return AgentResponse(
            intent=intent,
            tool="schedule_analysis",
            answer=(
                f"일정을 분석했어요. 충돌 {len(conflicts)}개와 "
                f"빈 시간 {len(free_slots)}개를 찾았어요."
            ),
            data={
                "planner": results.get("planner_query", {}),
                "scheduleAnalysis": analysis,
            },
            metadata={
                **metadata,
                "conflictCount": len(conflicts),
                "freeSlotCount": len(free_slots),
            },
            evidence=evidence,
        )

    if intent is AgentIntent.COMPOSITE_READ:
        notice_data = results.get("academic_list") or results.get("academic_search") or {}
        planner_data = results.get("planner_query") or {}
        has_notice = any(key in results for key in ("academic_list", "academic_search", "academic_detail"))
        has_planner = "planner_query" in results
        notice_count = len(notice_data.get("notices", [])) if isinstance(notice_data, dict) else 0
        if "academic_detail" in results and not notice_count:
            notice_count = 1
        scheduled_count = len(planner_data.get("scheduled", [])) if isinstance(planner_data, dict) else 0
        library_count = len(planner_data.get("library", [])) if isinstance(planner_data, dict) else 0
        analysis = results.get("schedule_analysis")
        conflicts = analysis.get("conflicts", []) if isinstance(analysis, dict) else []
        free_slots = analysis.get("freeSlots", []) if isinstance(analysis, dict) else []
        if isinstance(analysis, dict):
            metadata["conflictCount"] = len(conflicts) if isinstance(conflicts, list) else 0
            metadata["freeSlotCount"] = len(free_slots) if isinstance(free_slots, list) else 0
        if has_notice and has_planner:
            answer = (
                f"공지 {notice_count}개와 일정 {scheduled_count}개, "
                f"미배치 Todo {library_count}개를 확인했어요."
            )
        elif has_planner:
            answer = f"일정 {scheduled_count}개와 미배치 Todo {library_count}개를 확인했어요."
        elif has_notice:
            answer = f"공지 {notice_count}개를 확인했어요."
        else:
            answer = "요청한 조회 결과가 없어요."
        if isinstance(analysis, dict):
            answer += f" 충돌 {metadata['conflictCount']}개와 빈 시간 {metadata['freeSlotCount']}개도 계산했어요."
        return AgentResponse(
            intent=intent,
            tool="composite_read",
            answer=answer,
            data=data,
            metadata=metadata,
            evidence=evidence,
        )

    if intent is AgentIntent.SYNC_STATUS:
        status = data if isinstance(data, dict) else {}
        return AgentResponse(
            intent=intent,
            tool="sync_status",
            answer=f"공지 {status.get('noticeCount', 0)}개와 동기화 상태를 확인했어요.",
            data=data,
            metadata=metadata,
            evidence=evidence,
        )

    if state.get("crag_status") == "deny":
        reason = state.get("crag_reason") or "지원하지 않는 요청입니다."
        return AgentResponse(
            intent=intent,
            answer=reason,
            data=None,
            metadata=metadata,
            status="error",
            evidence=evidence,
        )

    return AgentResponse(
        intent=AgentIntent.UNSUPPORTED,
        answer="공지 조회 또는 시간표·일정·Todo 조회 질문으로 말해 주세요.",
        metadata=metadata,
        evidence=evidence,
    )


def _notice_detail_payload(data: Any) -> dict[str, Any]:
    """단일·복합 공지 결과에서 상세 공지 payload를 동일하게 꺼낸다."""

    if not isinstance(data, dict):
        return {}
    nested = data.get("notice")
    if isinstance(nested, dict):
        return nested
    return data


def _backend_error_answer(error_code: str) -> str:
    """백엔드 내부 오류 코드를 사용자에게 안전한 문장으로 매핑한다."""

    if error_code == "AUTH_REQUIRED":
        return "로그인이 필요합니다."
    if error_code == "BACKEND_TIMEOUT":
        return "백엔드 응답이 늦어 데이터를 가져오지 못했어요. 잠시 후 다시 시도해 주세요."
    return "백엔드 데이터를 가져오지 못했어요. 잠시 후 다시 시도해 주세요."


def _legacy_tool_name(results: dict[str, Any], errors: dict[str, Any]) -> str | None:
    """이전 프론트가 기대하는 도구 이름으로 단일 결과를 변환한다."""

    key = next(iter(results or errors), None)
    return {"academic_list": "get_notice_list", "planner_query": "get_planner_items"}.get(key, key)


def _mutation_tool_name(mutations: list[dict[str, Any]]) -> str | None:
    """여러 쓰기 결과가 어떤 도구였는지 응답용 이름으로 요약한다."""

    names = {str(item.get("tool")) for item in mutations if item.get("tool")}
    if len(names) == 1:
        return next(iter(names))
    return "composite_mutation"
