"""외부 호출자가 사용하는 공개 LangGraph API facade.

실제 그래프 구현은 :mod:`graph_impl`에 두고, 이 얇은 facade는 공개 import
경로를 고정한다. 완료·취소된 실행 뒤 새 질문이 들어오면 일회성 필드를
초기화하고, 같은 thread의 resume은 기존 체크포인트에 이어 붙인다.

체크포인터의 ``thread_id``가 대화 기억을 분리하고, 이 모듈은 새 질문과
``Command(resume=...)``를 올바른 입력 형태로 만들어 내부 그래프에 전달한다.
"""

from __future__ import annotations

import uuid
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from . import graph_impl as _impl
from .evidence import verify_read_results
from .models import AgentIntent, AgentQueryRequest, AgentResponse, IntentPlan, ToolPlan


AgentState = _impl.AgentState
QuestionRouter = _impl.QuestionRouter
READ_TOOL_NAMES = _impl.READ_TOOL_NAMES
WRITE_TOOL_NAMES = _impl.WRITE_TOOL_NAMES
DEFAULT_CHECKPOINTER = _impl.DEFAULT_CHECKPOINTER


def build_graph(client, cookie: str, router=None, checkpointer=None):
    """내부 그래프를 인증 client·router·checkpointer와 함께 컴파일한다."""

    return _impl.build_graph(client, cookie, router=router, checkpointer=checkpointer)


async def run_agent(
    question: str,
    cookie: str,
    client,
    router=None,
    *,
    checkpointer=None,
    thread_id: str | None = None,
    resume: Any | None = None,
) -> AgentResponse:
    """thread를 새 질문으로 시작하거나 HITL resume 명령으로 이어간다."""

    request = AgentQueryRequest(question=question, thread_id=thread_id, resume=resume)
    active_thread_id = request.thread_id or uuid.uuid4().hex
    _impl.logger.info(
        "agent-request stage=start threadId=%s mode=%s question=%s",
        active_thread_id,
        "resume" if request.resume is not None else "question",
        _impl._safe_log_value(request.question),
    )
    graph = build_graph(client, cookie, router=router, checkpointer=checkpointer)
    config = {"configurable": {"thread_id": active_thread_id}}
    # resume이 없으면 새 질문을 그래프 메시지로 시작하고, 있으면 같은 thread의
    # interrupt 지점으로만 값을 전달한다.
    if request.resume is None:
        # Messages are retained for context; all execution outputs are per-query.
        graph_input: Any = {
            "question": request.question,
            "messages": [HumanMessage(content=request.question)],
            "intent": AgentIntent.UNSUPPORTED,
            "router_source": "fallback",
            "hitl_reinterpret_source": None,
            "intent_plan": IntentPlan(intent=AgentIntent.UNSUPPORTED),
            "tool_plan": ToolPlan(),
            "crag_status": None,
            "crag_reason": None,
            "extracted_slots": {},
            "missing_fields": [],
            "ambiguous_fields": [],
            "todo_selection_status": None,
            "tool_results": {},
            "tool_errors": {},
            "mutation_results": [],
            "verification": {},
            "evidence": [],
            "approval_state": None,
            "pending_action": None,
            "data": None,
            "error_code": None,
            "response": None,
        }
    else:
        # Resume keeps the suspended draft and appends the human decision.
        graph_input = Command(
            resume=request.resume,
            update={"messages": [HumanMessage(content=_impl._resume_text(request.resume))]},
        )
    try:
        result = await graph.ainvoke(graph_input, config=config)
    except Exception as exc:
        _impl.logger.exception("Agent graph failed: %s", type(exc).__name__)
        response = AgentResponse(
            intent=AgentIntent.UNSUPPORTED,
            answer="Agent 요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.",
            status="error",
            thread_id=active_thread_id,
            metadata={"errorCode": "AGENT_GRAPH_ERROR"},
        )
        _log_response(response)
        return response

    # interrupt는 fields/selection/approval 세 종류로 프론트에 필요한 schema를
    # metadata로 돌려준다. 실제 대화 상태는 checkpointer에 남아 있다.
    interrupt_data = result.get("__interrupt__")
    if interrupt_data:
        interrupt_value = interrupt_data[0].value
        interrupt_type = interrupt_value.get("type") if isinstance(interrupt_value, dict) else "fields"
        status = "awaiting_approval" if interrupt_type == "approval" else "needs_input"
        pending_question = (
            interrupt_value.get("question") if isinstance(interrupt_value, dict) else str(interrupt_value)
        )
        metadata = {
            "routerSource": result.get("router_source", "fallback"),
            "hitlReinterpretSource": result.get("hitl_reinterpret_source"),
            "missingFields": result.get("missing_fields", []),
            "ambiguousFields": result.get("ambiguous_fields", []),
            "cragReason": result.get("crag_reason"),
        }
        if metadata["hitlReinterpretSource"] is None:
            metadata.pop("hitlReinterpretSource")
        if isinstance(interrupt_value, dict) and interrupt_type == "todo_selection":
            metadata.update({
                "selectionType": "todo",
                "candidateOptions": interrupt_value.get("candidates", []),
            })
        if isinstance(interrupt_value, dict) and interrupt_value.get("inputSchema"):
            metadata["inputSchema"] = interrupt_value["inputSchema"]
        response = AgentResponse(
            intent=_impl._coerce_intent(result.get("intent")),
            answer=pending_question or "추가 정보가 필요합니다.",
            status=status,
            thread_id=active_thread_id,
            pending_question=pending_question,
            tool_plan=result.get("tool_plan"),
            metadata=metadata,
        )
        _impl.logger.info(
            "agent-response stage=interrupt threadId=%s status=%s intent=%s missing=%s",
            active_thread_id,
            status,
            response.intent.value,
            response.metadata.get("missingFields", []),
        )
        return response

    response = result.get("response")
    if isinstance(response, AgentResponse):
        final_response = _attach_evidence_verification(response.model_copy(update={"thread_id": active_thread_id}))
        _log_response(final_response)
        return final_response
    if isinstance(response, dict):
        parsed = AgentResponse.model_validate(response).model_copy(update={"thread_id": active_thread_id})
        final_response = _attach_evidence_verification(parsed)
        _log_response(final_response)
        return final_response
    final_response = AgentResponse(
        intent=_impl._coerce_intent(result.get("intent")),
        answer="Agent 응답을 만들지 못했어요.",
        status="error",
        thread_id=active_thread_id,
        metadata={"errorCode": "MISSING_RESPONSE"},
    )
    _log_response(final_response)
    return final_response


def _log_response(response: AgentResponse) -> None:
    """민감정보 없이 최종 응답을 한 줄 trace로 남긴다."""

    _impl.logger.info(
        "agent-response stage=end threadId=%s status=%s intent=%s tool=%s metadataKeys=%s evidenceCount=%s",
        response.thread_id,
        response.status,
        response.intent.value,
        response.tool or "",
        sorted(response.metadata),
        len(response.evidence),
    )


def _attach_evidence_verification(response: AgentResponse) -> AgentResponse:
    """응답의 읽기 결과를 다시 검증해 metadata에 상태를 붙인다."""

    if response.status != "completed" or response.intent in {
        AgentIntent.TODO_CREATE,
        AgentIntent.TODO_UPDATE,
        AgentIntent.TODO_DELETE,
        AgentIntent.SCHEDULE_MUTATION,
    }:
        return response
    results = _evidence_inputs(response)
    decisions = verify_read_results(results)
    if not decisions:
        return response
    metadata = dict(response.metadata)
    metadata["evidenceVerification"] = {
        key: decision.model_dump() for key, decision in decisions.items()
    }
    return response.model_copy(update={"metadata": metadata})


def _evidence_inputs(response: AgentResponse) -> dict[str, Any]:
    """레거시 응답에서 Evidence verifier가 읽을 최소 입력을 만든다."""

    data = response.data
    if not isinstance(data, dict):
        return {}
    if response.intent is AgentIntent.COMPOSITE_READ:
        inputs: dict[str, Any] = {}
        if "notices" in data:
            inputs["academic_list"] = {"notices": data["notices"]}
        if isinstance(data.get("planner"), dict):
            inputs["planner_query"] = data["planner"]
        return inputs
    if response.tool in {"academic_list", "get_notice_list"}:
        return {"academic_list": data}
    if response.tool == "academic_search":
        return {"academic_search": data}
    if response.tool == "academic_detail":
        return {"academic_detail": data}
    if response.tool == "get_planner_items":
        return {"planner_query": data}
    if response.tool in {"deadline_summary", "schedule_analysis"}:
        planner = data.get("planner")
        return {"planner_query": planner} if isinstance(planner, dict) else {}
    return {}


__all__ = [
    "AgentState",
    "DEFAULT_CHECKPOINTER",
    "QuestionRouter",
    "READ_TOOL_NAMES",
    "WRITE_TOOL_NAMES",
    "build_graph",
    "run_agent",
]
