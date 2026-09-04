"""Public LangGraph API with thread-safe query initialization.

The graph implementation lives in :mod:`graph_impl`; this small facade keeps
the public import stable and clears one-shot fields when a thread receives a
new question after a completed or cancelled run.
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
    """Compile the underlying graph while preserving the original API."""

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
    """Run or resume one conversation thread with clean per-query state."""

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
    """Emit a compact terminal trace for each request without dumping user data."""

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
    """Expose deterministic read-result verification in response metadata."""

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
