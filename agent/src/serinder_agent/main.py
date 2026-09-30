"""Serinder Agent의 FastAPI 조립 지점.

요청에서 세션 Cookie와 thread id를 읽고, 설정된 v3 planner·backend client·
MemorySaver를 그래프에 주입한다. 이 파일은 HTTP 수명주기와 인증 경계에 집중한다.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from collections.abc import Callable
import json
import logging
from pathlib import Path
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver

from .backend_client import BackendClient
from .config import Settings
from .chat_store import ChatStore, owner_key_from_cookie
from .graph_v3 import run_agent_v3
from .models import AgentIntent, AgentMessage, AgentQueryRequest, AgentResponse, AgentThread, AgentThreadCreateRequest
from .observability import agent_query_span, phoenix_tracing, record_agent_response, record_v4_interpretation
from .v3.planner import create_v3_planner
from .v3.public_response import project_public_response
from .v4.backend_adapter import BackendAdapter
from .v4.approval import Approval, approve
from .v4.changes import ChangeSet, prepare_changes
from .v4.executor import ExecutionResult, execute_changes
from .v4.graph import build_graph_v4
from .v4.interpretation import decide_interpretation, to_legacy_request
from .v4.interpretation_models import Interpretation, ResolvedInterpretation
from .v4.interpretation_state import InterpretationSnapshot, load_interpretation_snapshot
from .v4.models import (
    REQUEST_ADAPTER,
    SCHEDULE_CHANGE_REQUEST_TYPES,
    TARGETED_TODO_CHANGE_REQUEST_TYPES,
    UpdateTodoRequest,
)
from .v4.persistence import Ledger, SqliteMutationLedger, StateStore
from .v4.presenter import PublicResponse, present_change_set, present_execution, present_interpretation
from .v4.request_parser import InterpretationError, parse_interpretation, parse_request
from .v4.workflows import GatherOutcome, RunTrace, WorkflowContext


_LEGACY_PRIVATE_MARKERS = (
    'ValidationError', 'input_value', 'errors.pydantic.dev', 'matchReasons',
    'selectedTodo', 'displayOrder', 'folderId', 'courseId', 'score:', ' ID:',
)


def _safe_legacy_answer(response: AgentResponse) -> str:
    if not any(marker in response.answer for marker in _LEGACY_PRIVATE_MARKERS):
        return response.answer
    return {
        'completed': '이전 작업은 완료됐습니다. 내부 실행 정보는 표시하지 않습니다.',
        'needs_input': '이전 입력 요청입니다. 필요한 경우 요청을 다시 입력해 주세요.',
        'awaiting_approval': '이전 승인 요청입니다. 필요한 경우 요청을 다시 입력해 주세요.',
        'cancelled': '이전 요청은 취소됐습니다.',
    }.get(response.status, '이전 작업을 완료하지 못했습니다. 필요한 경우 다시 요청해 주세요.')


def configure_agent_logging() -> None:
    """Uvicorn 실행에서도 Agent 단계 로그가 보이도록 전용 logger를 설정한다."""

    agent_logger = logging.getLogger("serinder_agent")
    agent_logger.setLevel(logging.INFO)
    # Keep propagation enabled so pytest/caplog and host applications can also
    # collect the same records; the marked handler below covers plain Uvicorn.
    agent_logger.propagate = True
    if any(getattr(handler, "_serinder_agent_handler", False) for handler in agent_logger.handlers):
        return

    handler = logging.StreamHandler()
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    # Uvicorn's reload mode can import the app more than once in one process.
    handler._serinder_agent_handler = True  # type: ignore[attr-defined]
    agent_logger.addHandler(handler)


def create_app(
    backend_client: BackendClient | None = None,
    settings: Settings | None = None,
    chat_store: ChatStore | None = None,
    v3_planner=None,
    v4_model=None,
    now_provider: Callable[[], datetime] | None = None,
) -> FastAPI:
    """의존성을 주입한 FastAPI 앱을 만들고 종료 시 소유 client를 닫는다."""

    configure_agent_logging()
    active_settings = settings or Settings()
    active_client = backend_client or BackendClient(
        active_settings.java_backend_url,
        active_settings.backend_timeout_seconds,
    )
    owns_client = backend_client is None
    active_chat_store = chat_store or ChatStore(_chat_db_path(active_settings))
    owns_chat_store = chat_store is None
    active_v3_planner = v3_planner if v3_planner is not None else create_v3_planner(active_settings)
    active_v4_model = v4_model if v4_model is not None else getattr(active_v3_planner, "model", None)
    v4_state_store = StateStore(active_chat_store.path)
    v4_ledger = Ledger(active_chat_store.path)

    # 테스트에서는 client/planner를 직접 주입할 수 있고, 운영 앱만 자체 client를
    # 생성한다. 이 구분 덕분에 테스트가 실제 네트워크에 의존하지 않는다.
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """앱 수명 동안 client를 공유하고 자체 생성 client만 종료한다."""

        with phoenix_tracing() as provider:
            app.state.phoenix_provider = provider
            try:
                yield
            finally:
                if owns_client:
                    await active_client.aclose()
                if owns_chat_store:
                    active_chat_store.close()
                v4_state_store.close()
                v4_ledger.close()

    app = FastAPI(
        title="Serinder Agent",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.backend_client = active_client
    app.state.v3_planner = active_v3_planner
    app.state.v4_model = active_v4_model
    app.state.v4_state_store = v4_state_store
    app.state.v4_ledger = v4_ledger
    app.state.now_provider = now_provider or (lambda: datetime.now(ZoneInfo("Asia/Seoul")))
    # MemorySaver는 thread_id별 상태를 프로세스 메모리에 보존한다. 서버 재시작
    # 뒤까지 영구 보존하려면 이 지점을 DB checkpointer로 교체하면 된다.
    app.state.checkpointer = MemorySaver()
    app.state.chat_store = active_chat_store
    app.state.phoenix_provider = None

    @app.get("/health")
    async def health() -> dict[str, str]:
        """프로세스가 요청을 받을 수 있는지 확인하는 가벼운 health endpoint."""

        return {"status": "ok"}

    @app.post("/agent/query", response_model=AgentResponse)
    async def query_agent(payload: AgentQueryRequest, request: Request) -> AgentResponse:
        """브라우저 Cookie를 그래프에 전달하고 질문 또는 HITL resume을 실행한다."""

        cookie, owner_key = _request_owner(request)
        if payload.resume is not None:
            if not payload.thread_id:
                raise HTTPException(status_code=422, detail="재개할 채팅방 식별자가 필요합니다.")
            # 삭제됐거나 알 수 없는 대화는 새 실행으로 복구하지 않는다.
            thread = active_chat_store.get_thread(owner_key, payload.thread_id)
        else:
            thread = _thread_for_query(
                active_chat_store,
                owner_key,
                payload.thread_id,
                title=_thread_title(
                    f"[{payload.engine}] {payload.question}"
                    if payload.comparison_id else payload.question
                ),
            )
        if thread is None:
            raise HTTPException(status_code=404, detail="채팅방을 찾을 수 없습니다.")
        if payload.comparison_id is not None:
            active_chat_store.mark_thread_comparison(
                owner_key,
                thread.thread_id,
                str(payload.comparison_id),
            )
        previous_messages = active_chat_store.list_messages(owner_key, thread.thread_id)
        if payload.resume is not None and active_chat_store.is_comparison_thread(
            owner_key,
            thread.thread_id,
        ):
            raise HTTPException(
                status_code=409,
                detail="비교 실행으로 생성된 채팅방에서는 변경을 승인하거나 재개할 수 없습니다.",
            )
        request_message_id = uuid.uuid4().hex
        # Store the user message before invoking the graph so a provider failure
        # still leaves an auditable question in the selected room.
        active_chat_store.append_message(
            thread.thread_id,
            owner_key,
            "human",
            payload.question,
            message_id=request_message_id,
        )
        persisted_roles: set[str] = set()

        def persist_graph_message(message) -> None:
            record = _message_record(message)
            if record is None:
                return
            persisted_roles.add(record["role"])
            active_chat_store.append_message(
                thread.thread_id,
                owner_key,
                record["role"],
                record["content"],
                name=record.get("name"),
                payload=record.get("payload"),
                message_id=record.get("id"),
            )

        interpretation_telemetry: dict = {}
        with agent_query_span(
            app.state.phoenix_provider,
            thread_id=thread.thread_id,
            engine=payload.engine,
            comparison_id=str(payload.comparison_id) if payload.comparison_id else None,
        ) as query_span:
            if payload.engine == "v4":
                response = await _run_agent_v4(
                    payload.question,
                    cookie,
                    owner_key,
                    thread.thread_id,
                    app.state.backend_client,
                    app.state.v4_model,
                    app.state.v4_state_store,
                    app.state.v4_ledger,
                    resume=payload.resume,
                    interpretation_mode=active_settings.v4_interpretation_mode,
                    interpretation_telemetry=interpretation_telemetry,
                    reference_now=app.state.now_provider(),
                )
            else:
                response = await run_agent_v3(
                    payload.question,
                    cookie,
                    app.state.backend_client,
                    planner=app.state.v3_planner,
                    journal=active_chat_store.v3_journal,
                    owner=owner_key,
                    checkpointer=app.state.checkpointer,
                    # The HTTP layer creates the room before execution. Pass that
                    # concrete id into MemorySaver so graph state and SQLite history
                    # share exactly one conversation thread on the first request too.
                    thread_id=thread.thread_id,
                    resume=payload.resume,
                    history=[message.model_dump(by_alias=True, mode="json") for message in previous_messages],
                    message_id=request_message_id,
                    message_sink=persist_graph_message,
                )
                response = project_public_response(response)
            response_metadata = {**response.metadata, "graphVersion": payload.engine}
            if payload.comparison_id is not None:
                response_metadata["comparisonId"] = str(payload.comparison_id)
            response = response.model_copy(update={"metadata": response_metadata})
            record_agent_response(
                query_span,
                status=response.status,
                intent=response.intent.value,
            )
            if payload.engine == "v4":
                kind = response_metadata.get("requestKind")
                record_v4_interpretation(
                    query_span,
                    parser_version=response_metadata.get("parserVersion") or (
                        "atomic-v1" if active_settings.v4_interpretation_mode == "atomic" else "legacy-v1"
                    ),
                    status=response_metadata.get("interpretationStatus") or (
                        "resolved" if kind else response.status
                    ),
                    operation_kinds=[kind] if kind else [],
                    routing_reason=response_metadata.get("routingReason") or (
                        "dispatch_single" if kind else response_metadata.get("executionStatus")
                    ),
                    retry_count=interpretation_telemetry.get("retry_count"),
                    input_tokens=interpretation_telemetry.get("input_tokens"),
                    output_tokens=interpretation_telemetry.get("output_tokens"),
                    cache_tokens=interpretation_telemetry.get("cache_tokens"),
                    latency_ms=interpretation_telemetry.get("latency_ms"),
                )
        # An interrupt or an exceptional graph run has no final AIMessage. Keep
        # the visible Agent response in the same message stream in that case;
        # INSERT OR IGNORE also enriches a graph AIMessage with full response JSON.
        active_chat_store.append_message(
            thread.thread_id,
            owner_key,
            "ai",
            response.answer,
            name="Serinder AI",
            payload=response.model_dump(by_alias=True, mode="json"),
            message_id=f"ai:{request_message_id}",
        )
        return response

    @app.get("/agent/threads", response_model=list[AgentThread])
    async def list_agent_threads(request: Request) -> list[AgentThread]:
        """로그인한 계정의 채팅방 목록을 최근 사용 순으로 반환."""

        _, owner_key = _request_owner(request)
        return active_chat_store.list_threads(owner_key)

    @app.post(
        "/agent/threads",
        response_model=AgentThread,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_agent_thread(
        payload: AgentThreadCreateRequest,
        request: Request,
    ) -> AgentThread:
        """새 독립 thread_id를 가진 채팅방을 만든다."""

        _, owner_key = _request_owner(request)
        return active_chat_store.create_thread(
            owner_key,
            title=payload.title,
        )

    @app.get("/agent/threads/{thread_id}/messages", response_model=list[AgentMessage])
    async def list_agent_messages(thread_id: str, request: Request) -> list[AgentMessage]:
        """선택한 채팅방의 Human/Tool/AI 메시지를 오래된 순으로 반환."""

        _, owner_key = _request_owner(request)
        if active_chat_store.get_thread(owner_key, thread_id) is None:
            raise HTTPException(status_code=404, detail="채팅방을 찾을 수 없습니다.")
        messages = active_chat_store.list_messages(owner_key, thread_id)
        projected = []
        for message in messages:
            if message.role == 'tool':
                continue
            payload = message.payload
            metadata = payload.get('metadata') if isinstance(payload, dict) else None
            if (message.role == 'ai' and isinstance(payload, dict)
                    and isinstance(metadata, dict) and metadata.get('graphVersion') == 'v3'):
                try:
                    public = project_public_response(AgentResponse.model_validate(payload))
                    safe_answer = _safe_legacy_answer(public)
                    if safe_answer != public.answer:
                        public = public.model_copy(update={
                            'answer': safe_answer,
                            'pending_question': (safe_answer if public.pending_question else None),
                        })
                    projected.append(message.model_copy(update={
                        'content': safe_answer,
                        'payload': public.model_dump(by_alias=True, mode='json'),
                    }))
                except (TypeError, ValueError):
                    projected.append(message.model_copy(update={
                        'content': '이전 작업 기록을 표시할 수 없습니다.',
                        'payload': None,
                    }))
                continue
            projected.append(message)
        return projected

    @app.patch("/agent/threads/{thread_id}", response_model=AgentThread)
    async def rename_agent_thread(
        thread_id: str,
        payload: AgentThreadCreateRequest,
        request: Request,
    ) -> AgentThread:
        """채팅방 제목을 수정."""

        _, owner_key = _request_owner(request)
        if not payload.title:
            raise HTTPException(status_code=422, detail="채팅방 제목을 입력해 주세요.")
        renamed = active_chat_store.rename_thread(owner_key, thread_id, payload.title)
        if renamed is None:
            raise HTTPException(status_code=404, detail="채팅방을 찾을 수 없습니다.")
        return renamed

    @app.delete("/agent/threads/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
    async def delete_agent_thread(thread_id: str, request: Request) -> None:
        """채팅방과 대화 기록을 삭제."""

        _, owner_key = _request_owner(request)
        if not active_chat_store.delete_thread(owner_key, thread_id):
            raise HTTPException(status_code=404, detail="채팅방을 찾을 수 없습니다.")

    return app


async def _run_agent_v4(
    question: str,
    cookie: str,
    owner: str,
    thread_id: str,
    client,
    model,
    state_store: StateStore,
    ledger: Ledger,
    *,
    resume=None,
    interpretation_mode: str = "legacy",
    interpretation_telemetry: dict | None = None,
    reference_now: datetime | None = None,
) -> AgentResponse:
    """테스트 선택기로 호출한 v4의 고정 workflow slice를 실행한다."""

    if resume is not None:
        prior = state_store.load(owner, thread_id)
        response = await _resume_agent_v4(
            question,
            cookie,
            owner,
            thread_id,
            client,
            model,
            state_store,
            ledger,
            resume,
            interpretation_mode,
            interpretation_telemetry,
            reference_now,
        )
        if prior and not (isinstance(resume, dict) and resume.get("intentChange")):
            parser_version = prior.get("parser_version")
            if parser_version:
                current = state_store.load(owner, thread_id)
                if current and current.get("stage") != "interpretation_closed":
                    current["parser_version"] = parser_version
                    if prior.get("origin_interrupt_id") and not current.get("origin_interrupt_id"):
                        current["origin_interrupt_id"] = prior["origin_interrupt_id"]
                    state_store.save(owner, thread_id, current)
                response = response.model_copy(update={
                    "metadata": {**response.metadata, "parserVersion": parser_version},
                })
        return response
    previous = state_store.load(owner, thread_id)
    if previous and previous.get("interrupt_id") and previous.get("stage") != "interpretation_closed":
        # A new explicit question supersedes every older approval/input ID,
        # even when the new question is rejected before graph dispatch.
        state_store.save(owner, thread_id, {
            "stage": "interpretation_closed", "interrupt_id": uuid.uuid4().hex,
            "response": _v4_resume_error(thread_id, "이전 요청은 새 질문으로 종료됐어요.", "STATE_SUPERSEDED"),
        })
    now = reference_now or datetime.now(ZoneInfo("Asia/Seoul"))
    parser_context = {"reference_now": now, "timezone": "Asia/Seoul"}
    if interpretation_mode == "atomic":
        try:
            interpretation = await parse_interpretation(
                question, parser_context, model, telemetry=interpretation_telemetry,
            )
        except InterpretationError as exc:
            return _v4_resume_error(thread_id, "요청을 해석하지 못했어요. 다시 입력해 주세요.", exc.code)
        decision = decide_interpretation(interpretation)
        if decision.action != "dispatch_single":
            interrupt_id = uuid.uuid4().hex if decision.action in {"clarify", "confirm_scope"} else None
            if interrupt_id:
                state_store.save(owner, thread_id, InterpretationSnapshot(
                    original_question=question, interpretation=interpretation,
                    reference_now=now, timezone="Asia/Seoul", interrupt_id=interrupt_id,
                ))
            return _v4_interpretation_response(
                interpretation, decision.action, decision.reason, thread_id, interrupt_id,
            )
        request = to_legacy_request(decision.operation, parser_context)
    else:
        request = await parse_request(question, parser_context, model)
    graph = build_graph_v4(
        BackendAdapter(client, cookie),
        state_store=state_store,
    )
    state = await graph.ainvoke({
        "owner": owner,
        "thread_id": thread_id,
        "request": request,
        "context": WorkflowContext(
            reference_now=request.reference_now or now,
            timezone=request.timezone,
        ),
    })
    if interpretation_mode == "atomic":
        state["parser_version"] = "atomic-v1"
        state_store.save(owner, thread_id, state)
    return _v4_response(state, thread_id)


async def _resume_agent_v4(
    question: str,
    cookie: str,
    owner: str,
    thread_id: str,
    client,
    model,
    state_store: StateStore,
    ledger: Ledger,
    resume,
    interpretation_mode: str = "legacy",
    interpretation_telemetry: dict | None = None,
    reference_now: datetime | None = None,
) -> AgentResponse:
    snapshot = state_store.load(owner, thread_id)
    if snapshot is None:
        return _v4_resume_error(thread_id, "재개할 v4 작업을 찾지 못했어요.", "STATE_NOT_FOUND")

    effective_mode = "atomic" if snapshot.get("parser_version") == "atomic-v1" else "legacy"
    interrupt_id = snapshot.get("interrupt_id")
    if isinstance(resume, dict) and snapshot.get("origin_interrupt_id") is not None and resume.get("interruptId") == snapshot.get("origin_interrupt_id"):
        return _v4_response(snapshot, thread_id)
    if snapshot.get("stage") == "interpretation_closed":
        if isinstance(resume, dict) and resume.get("interruptId") == interrupt_id:
            return AgentResponse.model_validate(snapshot["response"])
        return _v4_resume_error(thread_id, "현재 확인 요청과 일치하지 않아요.", "INTERRUPT_MISMATCH")
    if not isinstance(resume, dict) or resume.get("interruptId") != interrupt_id:
        return _v4_resume_error(thread_id, "현재 확인 요청과 일치하지 않아요.", "INTERRUPT_MISMATCH")

    interpretation_snapshot = load_interpretation_snapshot(snapshot)
    if interpretation_snapshot is not None:
        return await _resume_interpretation_v4(
            interpretation_snapshot, resume, cookie, owner, thread_id,
            client, model, state_store, interpretation_telemetry,
        )

    request = REQUEST_ADAPTER.validate_python(snapshot["request"])
    context = WorkflowContext.model_validate(snapshot["context"])
    change_set_raw = snapshot.get("change_set")
    change_set = ChangeSet.model_validate(change_set_raw) if change_set_raw else None

    completed = snapshot.get("execution_result")
    if completed is not None:
        result = ExecutionResult.model_validate(completed)
        public = present_execution(
            result,
            request_kind=request.kind,
            timezone_name=request.timezone,
        )
        return _v4_response({
            **snapshot,
            "request": request,
            "context": context,
            "response": public,
        }, thread_id)

    if resume.get("cancel") is True or resume.get("approved") is False:
        cancelled = change_set.model_copy(update={"status": "cancelled"}) if change_set else None
        public = (
            present_change_set(cancelled, context.candidates)
            if cancelled is not None
            else PublicResponse(status="cancelled", message="요청을 취소했어요.")
        )
        state_store.save(owner, thread_id, {
            **snapshot,
            "change_set": cancelled,
            "response": public,
        })
        return _v4_response({
            **snapshot,
            "request": request,
            "context": context,
            "change_set": cancelled,
            "response": public,
        }, thread_id)

    intent_change = resume.get("intentChange")
    if isinstance(intent_change, str) and intent_change.strip():
        return await _run_agent_v4(
            intent_change.strip(),
            cookie,
            owner,
            thread_id,
            client,
            model,
            state_store,
            ledger,
            interpretation_mode=interpretation_mode,
            interpretation_telemetry=interpretation_telemetry,
            reference_now=reference_now,
        )

    if change_set is not None and change_set.status == "needs_input":
        requery = resume.get("requery")
        if isinstance(requery, str) and requery.strip():
            inputs = request.inputs.model_copy(update={"target_query": requery.strip()})
            request = request.model_copy(update={
                "inputs": inputs,
                "revision": request.revision + 1,
                "status": "ready",
            })
            graph = build_graph_v4(
                BackendAdapter(client, cookie),
                state_store=state_store,
            )
            next_state = await graph.ainvoke({
                "owner": owner,
                "thread_id": thread_id,
                "request": request,
                "context": context,
            })
            return _v4_response(next_state, thread_id)
        selection = resume.get("selection")
        if type(selection) is int and 1 <= selection <= len(change_set.candidate_refs):
            selected_ref = change_set.candidate_refs[selection - 1]
            inputs = request.inputs.model_copy(update={"target_query": selected_ref})
            request = request.model_copy(update={
                "inputs": inputs,
                "revision": request.revision + 1,
                "status": "ready",
            })
            next_change_set = prepare_changes(request, context)
            next_interrupt_id = uuid.uuid4().hex
            public = present_change_set(next_change_set, context.candidates)
            next_state = {
                **snapshot,
                "request": request,
                "context": context,
                "change_set": next_change_set,
                "interrupt_id": next_interrupt_id,
                "response": public,
            }
            state_store.save(owner, thread_id, next_state)
            return _v4_response(next_state, thread_id)
        updated_request = _apply_v4_fields(request, resume, change_set.missing_fields)
        if updated_request is not None:
            graph = build_graph_v4(
                BackendAdapter(client, cookie),
                state_store=state_store,
            )
            next_state = await graph.ainvoke({
                "owner": owner,
                "thread_id": thread_id,
                "request": updated_request,
                "context": context,
            })
            return _v4_response(next_state, thread_id)

    if change_set is None:
        outcome_raw = snapshot.get("outcome")
        outcome = GatherOutcome.model_validate(outcome_raw) if outcome_raw else None
        if outcome is not None and outcome.status == "needs_input":
            change_request = _v4_resume_fields(resume).get("change_request")
            if (
                "inputs.changes" in outcome.missing_fields
                and isinstance(change_request, str)
                and change_request.strip()
                and isinstance(request, UpdateTodoRequest)
            ):
                supplement_question = (
                    f"{request.inputs.target_query or '대상 미지정'} Todo 수정. "
                    f"변경 내용: {change_request.strip()}"
                )
                supplement_context = {
                    "reference_now": context.reference_now,
                    "timezone": context.timezone,
                }
                if effective_mode == "atomic":
                    try:
                        interpretation = await parse_interpretation(
                            supplement_question, supplement_context, model,
                            telemetry=interpretation_telemetry,
                        )
                    except InterpretationError:
                        return _v4_response(snapshot, thread_id)
                    decision = decide_interpretation(interpretation)
                    supplemented = (
                        to_legacy_request(decision.operation, supplement_context)
                        if decision.action == "dispatch_single"
                        and decision.operation.kind == "update_todo"
                        else None
                    )
                else:
                    supplemented = await parse_request(
                        supplement_question, supplement_context, model,
                    )
                if effective_mode == "atomic" and not isinstance(supplemented, UpdateTodoRequest):
                    return _v4_response(snapshot, thread_id)
                if isinstance(supplemented, UpdateTodoRequest):
                    supplemented_inputs = supplemented.inputs.model_copy(update={
                        "target_query": (
                            supplemented.inputs.target_query
                            or request.inputs.target_query
                        ),
                    })
                    updated_request = supplemented.model_copy(update={
                        "request_id": request.request_id,
                        "revision": request.revision + 1,
                        "status": "ready",
                        "timezone": request.timezone,
                        "reference_now": request.reference_now,
                        "inputs": supplemented_inputs,
                    })
                    graph = build_graph_v4(
                        BackendAdapter(client, cookie),
                        state_store=state_store,
                    )
                    next_state = await graph.ainvoke({
                        "owner": owner,
                        "thread_id": thread_id,
                        "request": updated_request,
                        "context": context,
                    })
                    return _v4_response(next_state, thread_id)
            updated_request = _apply_v4_fields(request, resume, outcome.missing_fields)
            if updated_request is not None:
                graph = build_graph_v4(
                    BackendAdapter(client, cookie),
                    state_store=state_store,
                )
                next_state = await graph.ainvoke({
                    "owner": owner,
                    "thread_id": thread_id,
                    "request": updated_request,
                    "context": context,
                })
                return _v4_response(next_state, thread_id)

    if resume.get("approved") is True and change_set is not None:
        decision = approve(
            change_set,
            Approval(
                change_set_id=change_set.id,
                request_revision=change_set.request_revision,
                change_set_revision=change_set.revision,
                digest=change_set.approval_digest,
                owner=owner,
            ),
            owner,
        )
        if decision.status != "approved":
            return _v4_resume_error(
                thread_id,
                "승인할 변경안이 더 이상 유효하지 않아요.",
                decision.reason or "APPROVAL_REJECTED",
            )
        result = await execute_changes(
            decision.change_set,
            BackendAdapter(client, cookie),
            SqliteMutationLedger(
                ledger,
                owner=owner,
                thread_id=thread_id,
                change_set_id=change_set.id,
                candidates=context.candidates,
            ),
        )
        final_status = {
            "success": "completed",
            "partial": "partial",
            "failed": "failed",
            "unknown": "unknown",
            "reapproval_required": "failed",
        }[result.status]
        final_change_set = decision.change_set.model_copy(update={"status": final_status})
        public = present_execution(
            result,
            request_kind=request.kind,
            timezone_name=request.timezone,
        )
        next_state = {
            **snapshot,
            "request": request,
            "context": context,
            "change_set": final_change_set,
            "execution_result": result,
            "response": public,
        }
        state_store.save(owner, thread_id, next_state)
        return _v4_response(next_state, thread_id)

    return _v4_resume_error(thread_id, "입력 내용을 이해하지 못했어요.", "INVALID_RESUME")


async def _resume_interpretation_v4(
    snapshot: InterpretationSnapshot,
    resume: dict,
    cookie: str,
    owner: str,
    thread_id: str,
    client,
    model,
    state_store: StateStore,
    interpretation_telemetry: dict | None = None,
) -> AgentResponse:
    if resume.get("approved") is not None:
        return _v4_resume_error(thread_id, "범위 확인은 변경 승인이 아니에요.", "APPROVAL_NOT_REQUESTED")

    if resume.get("cancel") is True:
        response = AgentResponse(
            intent=AgentIntent.UNSUPPORTED, answer="요청을 취소했어요.",
            status="cancelled", threadId=thread_id,
            metadata={"graphVersion": "v4", "parserVersion": "atomic-v1"},
        )
        state_store.save(owner, thread_id, {
            "stage": "interpretation_closed", "interrupt_id": snapshot.interrupt_id,
            "response": response,
        })
        return response

    supplied = _v4_resume_fields(resume)
    if snapshot.interpretation.status == "partially_supported":
        choice = supplied.get("supported_only")
        if choice == "아니오":
            return await _resume_interpretation_v4(
                snapshot, {"cancel": True}, cookie, owner, thread_id,
                client, model, state_store, interpretation_telemetry,
            )
        if choice != "예":
            return _v4_resume_error(thread_id, "가능한 부분만 진행할지 선택해 주세요.", "INVALID_SCOPE_CHOICE")
        operations = snapshot.interpretation.supported_operations
        if len(operations) != 1:
            response = _v4_interpretation_response(
                snapshot.interpretation, "reject", "COMPOSITION_NOT_ENABLED",
                thread_id, None,
            )
            state_store.save(owner, thread_id, {
                "stage": "interpretation_closed", "interrupt_id": snapshot.interrupt_id,
                "response": response,
            })
            return response
        decision = decide_interpretation(
            ResolvedInterpretation(status="resolved", operations=operations)
        )
        if decision.action != "dispatch_single":
            return _v4_resume_error(thread_id, "이 작업은 아직 연결되지 않았어요.", "UNCONNECTED_CAPABILITY")
        interpretation = snapshot.interpretation
        origin_interrupt_id = snapshot.interrupt_id
    else:
        answer = supplied.get("interpretation_answer")
        if not isinstance(answer, str) or not answer.strip():
            return _v4_resume_error(thread_id, "추가 설명을 입력해 주세요.", "INVALID_CLARIFICATION")
        try:
            interpretation = await parse_interpretation(
                json.dumps({"original_question": snapshot.original_question,
                            "clarification_answer": answer.strip()}, ensure_ascii=False),
                {"reference_now": snapshot.reference_now, "timezone": snapshot.timezone},
                model,
                telemetry=interpretation_telemetry,
            )
        except InterpretationError as exc:
            return _v4_resume_error(thread_id, "요청을 해석하지 못했어요. 다시 입력해 주세요.", exc.code)
        decision = decide_interpretation(interpretation)
        origin_interrupt_id = snapshot.interrupt_id
        if decision.action != "dispatch_single":
            new_interrupt_id = uuid.uuid4().hex if decision.action in {"clarify", "confirm_scope"} else None
            if new_interrupt_id:
                state_store.save(owner, thread_id, InterpretationSnapshot(
                    original_question=snapshot.original_question,
                    interpretation=interpretation,
                    reference_now=snapshot.reference_now, timezone=snapshot.timezone,
                    interrupt_id=new_interrupt_id,
                ))
            response = _v4_interpretation_response(
                interpretation, decision.action, decision.reason, thread_id, new_interrupt_id,
            )
            if new_interrupt_id is None:
                state_store.save(owner, thread_id, {
                    "stage": "interpretation_closed", "interrupt_id": snapshot.interrupt_id,
                    "response": response,
                })
            return response

    request = to_legacy_request(decision.operation, {
        "reference_now": snapshot.reference_now, "timezone": snapshot.timezone,
    })
    graph = build_graph_v4(BackendAdapter(client, cookie), state_store=state_store)
    state = await graph.ainvoke({
        "owner": owner, "thread_id": thread_id, "request": request,
        "context": WorkflowContext(
            reference_now=snapshot.reference_now, timezone=snapshot.timezone,
        ),
    })
    state["origin_interrupt_id"] = origin_interrupt_id
    state_store.save(owner, thread_id, state)
    return _v4_response(state, thread_id)


def _v4_interpretation_response(
    interpretation: Interpretation,
    action: str,
    reason: str | None,
    thread_id: str,
    interrupt_id: str | None,
) -> AgentResponse:
    if action == "reject" and reason == "COMPOSITION_NOT_ENABLED":
        public = PublicResponse(
            status="unsupported",
            message="여러 작업을 한 번에 실행하는 기능은 아직 준비 중이에요. 한 작업씩 요청해 주세요.",
        )
    elif action == "reject" and reason == "UNCONNECTED_CAPABILITY":
        public = PublicResponse(status="unsupported", message="이 요청은 아직 연결되지 않았어요.")
    else:
        public = present_interpretation(interpretation)
    metadata = {
        "graphVersion": "v4", "parserVersion": "atomic-v1",
        "interpretationStatus": interpretation.status,
    }
    if reason:
        metadata["routingReason"] = reason
    if interrupt_id and public.status == "needs_input":
        metadata["interruptId"] = interrupt_id
        metadata["pendingKind"] = "fields"
        fields = []
        if public.interaction is not None and public.interaction.kind == "provide_input":
            for name in public.interaction.fields:
                if name == "interpretation_answer":
                    fields.append({"name": name, "label": "추가 설명", "type": "textarea"})
                elif name == "supported_only":
                    fields.append({"name": name, "label": "가능한 부분만 진행", "type": "select",
                                   "options": ["예", "아니오"]})
        metadata["inputSchema"] = {"type": "fields", "fields": fields}
    status_map = {"needs_input": "needs_input", "unsupported": "error", "failed": "error"}
    return AgentResponse(
        intent=AgentIntent.UNSUPPORTED,
        answer=public.message,
        data=public.model_dump(mode="json"),
        status=status_map.get(public.status, "error"),
        threadId=thread_id,
        pendingQuestion=public.message if public.status == "needs_input" else None,
        metadata=metadata,
    )


def _v4_response(state: dict, thread_id: str) -> AgentResponse:
    request = state["request"]
    public = state["response"]
    if isinstance(request, dict):
        request = REQUEST_ADAPTER.validate_python(request)
    if isinstance(public, dict):
        public = PublicResponse.model_validate(public)
    trace = state.get("trace", RunTrace())
    if isinstance(trace, dict):
        trace = RunTrace.model_validate(trace)
    status_map = {
        "success": "completed",
        "failed": "error",
        "needs_input": "needs_input",
        "unsupported": "error",
        "awaiting_approval": "awaiting_approval",
        "cancelled": "cancelled",
    }
    intent_map = {
        "list_todos": AgentIntent.PLANNER_LIST,
        "list_schedule": AgentIntent.PLANNER_LIST,
        "list_notices": AgentIntent.NOTICE_LIST,
        "search_notices": AgentIntent.NOTICE_SEARCH,
        "create_todo": AgentIntent.TODO_CREATE,
        "update_todo": AgentIntent.TODO_UPDATE,
        "delete_todo": AgentIntent.TODO_DELETE,
    }
    metadata = {
        "graphVersion": "v4",
        "requestKind": request.kind,
        "trace": trace.model_dump(mode="json"),
    }
    if state.get("parser_version"):
        metadata["parserVersion"] = state["parser_version"]
    interrupt_id = state.get("interrupt_id")
    if public.status in {"needs_input", "awaiting_approval"} and interrupt_id:
        metadata["interruptId"] = interrupt_id
    if public.status == "awaiting_approval":
        metadata["pendingKind"] = "approval"
    elif public.status == "needs_input":
        change_set = state.get("change_set")
        if isinstance(change_set, dict):
            change_set = ChangeSet.model_validate(change_set)
        context = state.get("context")
        if isinstance(context, dict):
            context = WorkflowContext.model_validate(context)
        if change_set is not None and change_set.candidate_refs and context is not None:
            by_ref = {item.selection_token: item for item in context.candidates}
            choices = [by_ref[ref] for ref in change_set.candidate_refs if ref in by_ref]
            metadata.update({
                "pendingKind": "selection",
                "selectionType": "todo",
                "allowRequery": True,
                "candidates": [{
                    "choice": index,
                    "title": item.title,
                    "courseName": item.course_name,
                    "scheduledDate": item.placement_date,
                    "dueDate": item.due_date,
                    "startsAt": item.planned_start,
                    "endsAt": item.planned_end,
                    "location": "시간표" if item.planned_start or item.placement_date else "보관함",
                    "completed": item.completed,
                } for index, item in enumerate(choices, start=1)],
            })
        elif change_set is not None and change_set.missing_fields:
            fields = [
                spec for path in change_set.missing_fields
                if (spec := _v4_field_spec(path)) is not None
            ]
            if fields:
                metadata.update({
                    "pendingKind": "fields",
                    "inputSchema": {"type": "fields", "fields": fields},
                })
        elif change_set is not None and isinstance(
            request,
            TARGETED_TODO_CHANGE_REQUEST_TYPES,
        ):
            metadata.update({
                "pendingKind": "selection",
                "selectionType": "todo",
                "allowRequery": True,
                "candidates": [],
            })
        else:
            outcome = state.get("outcome")
            if isinstance(outcome, dict):
                outcome = GatherOutcome.model_validate(outcome)
            if outcome is not None and outcome.missing_fields:
                fields = [
                    spec for path in outcome.missing_fields
                    if (spec := _v4_field_spec(path)) is not None
                ]
                if fields:
                    metadata.update({
                        "pendingKind": "fields",
                        "inputSchema": {"type": "fields", "fields": fields},
                    })
    return AgentResponse(
        intent=(
            AgentIntent.SCHEDULE_MUTATION
            if isinstance(request, SCHEDULE_CHANGE_REQUEST_TYPES)
            else intent_map.get(request.kind, AgentIntent.UNSUPPORTED)
        ),
        answer=public.message,
        data=public.model_dump(mode="json"),
        status=status_map[public.status],
        threadId=thread_id,
        pendingQuestion=public.message if public.status in {"needs_input", "awaiting_approval"} else None,
        metadata=metadata,
    )


def _v4_resume_error(thread_id: str, message: str, code: str) -> AgentResponse:
    return AgentResponse(
        intent=AgentIntent.UNSUPPORTED,
        answer=message,
        status="error",
        threadId=thread_id,
        metadata={"graphVersion": "v4", "executionStatus": code},
    )


def _apply_v4_fields(request, resume: dict, missing_fields: list[str]):
    inputs = request.inputs
    supplied_fields = _v4_resume_fields(resume)
    input_updates = {}
    timing_updates = {}
    for path in missing_fields:
        name = path.rsplit(".", 1)[-1]
        value = supplied_fields.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if path.startswith("inputs.timing."):
            timing_updates[name] = value
        elif hasattr(inputs, name):
            if name == "date_role":
                value = {
                    "마감일": "deadline",
                    "시간표 배치일": "placement",
                }.get(str(value), value)
            input_updates[name] = value
    if timing_updates and hasattr(inputs, "timing"):
        input_updates["timing"] = inputs.timing.model_copy(update=timing_updates)
    if not input_updates:
        return None
    return request.model_copy(update={
        "inputs": inputs.model_copy(update=input_updates),
        "revision": request.revision + 1,
        "status": "ready",
    })


def _v4_resume_fields(resume: dict) -> dict:
    fields = resume.get("fields")
    return fields if isinstance(fields, dict) else resume


def _v4_field_spec(path: str) -> dict | None:
    specs = {
        "inputs.title": {
            "name": "title",
            "label": "Todo 제목",
            "type": "text",
            "placeholder": "예: 장보기",
        },
        "inputs.target_query": {
            "name": "target_query",
            "label": "대상 Todo",
            "type": "text",
            "placeholder": "Todo 제목이나 구분할 단서",
        },
        "inputs.timing.date": {
            "name": "date",
            "label": "날짜",
            "type": "date",
        },
        "inputs.timing.start": {
            "name": "start",
            "label": "시작 시간",
            "type": "time",
            "step": 1800,
        },
        "inputs.timing.duration_minutes": {
            "name": "duration_minutes",
            "label": "소요 시간(분)",
            "type": "number",
            "min": 30,
            "max": 1440,
            "step": 30,
        },
        "inputs.date": {
            "name": "date",
            "label": "날짜",
            "type": "date",
        },
        "inputs.date_role": {
            "name": "date_role",
            "label": "날짜 종류",
            "type": "select",
            "options": ["마감일", "시간표 배치일"],
        },
        "inputs.changes": {
            "name": "change_request",
            "label": "변경 내용",
            "type": "textarea",
            "placeholder": "예: 제목을 과제 최종 복습으로 변경",
        },
    }
    return specs.get(path)


def _chat_db_path(settings: Settings) -> Path:
    """상대 chat DB 경로를 Agent 디렉터리 기준 절대 경로로 만든다."""

    path = Path(settings.agent_chat_db_path).expanduser()
    if path.is_absolute():
        return path
    return Path(__file__).resolve().parents[2] / path


def _request_owner(request: Request) -> tuple[str, str]:
    """요청 Cookie 존재와 owner hash를 한 곳에서 검증."""

    cookie = request.headers.get("cookie", "")
    if not cookie.strip():
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    try:
        return cookie, owner_key_from_cookie(cookie)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.") from exc


def _thread_for_query(
    store: ChatStore,
    owner_key: str,
    thread_id: str | None,
    *,
    title: str,
) -> AgentThread | None:
    """질문 thread를 owner에게 연결하거나 첫 요청이면 새 방을 만든다."""

    if thread_id:
        return store.ensure_thread(owner_key, thread_id, title=title)
    return store.create_thread(owner_key, title=title)


def _thread_title(question: str) -> str:
    """첫 질문으로 채팅방 제목을 짧게 만든다."""

    compact = " ".join(str(question or "").split())
    return compact[:40] or "새 채팅"


def _message_record(message) -> dict[str, object] | None:
    """LangChain 메시지를 ChatStore가 저장할 중립 record로 변환."""

    if isinstance(message, HumanMessage):
        role = "human"
    elif isinstance(message, AIMessage):
        role = "ai"
    elif isinstance(message, ToolMessage):
        role = "tool"
    else:
        return None
    extra = getattr(message, "additional_kwargs", {}) or {}
    payload = extra.get("response") if role == "ai" else extra.get("result")
    content = message.content
    if not isinstance(content, str):
        content = str(content)
    return {
        "id": getattr(message, "id", None),
        "role": role,
        "content": content,
        "name": getattr(message, "name", None),
        "payload": payload,
    }


app = create_app()
