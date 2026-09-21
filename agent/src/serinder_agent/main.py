"""Serinder Agent의 FastAPI 조립 지점.

요청에서 세션 Cookie와 thread id를 읽고, 설정된 v3 planner·backend client·
MemorySaver를 그래프에 주입한다. 이 파일은 HTTP 수명주기와 인증 경계에 집중한다.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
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
from .v3.planner import create_v3_planner
from .v4.backend_adapter import BackendAdapter
from .v4.graph import build_graph_v4
from .v4.persistence import StateStore
from .v4.request_parser import parse_request
from .v4.workflows import WorkflowContext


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

    # 테스트에서는 client/planner를 직접 주입할 수 있고, 운영 앱만 자체 client를
    # 생성한다. 이 구분 덕분에 테스트가 실제 네트워크에 의존하지 않는다.
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """앱 수명 동안 client를 공유하고 자체 생성 client만 종료한다."""

        yield
        if owns_client:
            await active_client.aclose()
        if owns_chat_store:
            active_chat_store.close()
        v4_state_store.close()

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
    # MemorySaver는 thread_id별 상태를 프로세스 메모리에 보존한다. 서버 재시작
    # 뒤까지 영구 보존하려면 이 지점을 DB checkpointer로 교체하면 된다.
    app.state.checkpointer = MemorySaver()
    app.state.chat_store = active_chat_store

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
                title=_thread_title(payload.question),
            )
        if thread is None:
            raise HTTPException(status_code=404, detail="채팅방을 찾을 수 없습니다.")
        previous_messages = active_chat_store.list_messages(owner_key, thread.thread_id)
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

        if payload.engine == "v4":
            response = await _run_agent_v4(
                payload.question,
                cookie,
                owner_key,
                thread.thread_id,
                app.state.backend_client,
                app.state.v4_model,
                app.state.v4_state_store,
                resume=payload.resume,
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
        response = response.model_copy(update={
            "metadata": {**response.metadata, "graphVersion": payload.engine},
        })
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
        return active_chat_store.list_messages(owner_key, thread_id)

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
    *,
    resume=None,
) -> AgentResponse:
    """테스트 선택기로 호출한 v4의 고정 workflow slice를 실행한다."""

    if resume is not None:
        return AgentResponse(
            intent=AgentIntent.UNSUPPORTED,
            answer="현재 v4 테스트 경로는 후속 승인 입력 연결을 준비 중이에요.",
            status="error",
            threadId=thread_id,
            metadata={"graphVersion": "v4", "executionStatus": "unsupported_resume"},
        )
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    request = await parse_request(
        question,
        {"reference_now": now, "timezone": "Asia/Seoul"},
        model,
    )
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
    public = state["response"]
    status_map = {
        "success": "completed",
        "failed": "error",
        "needs_input": "needs_input",
        "unsupported": "error",
    }
    intent_map = {
        "list_todos": AgentIntent.PLANNER_LIST,
        "list_schedule": AgentIntent.PLANNER_LIST,
        "list_notices": AgentIntent.NOTICE_LIST,
        "search_notices": AgentIntent.NOTICE_SEARCH,
    }
    return AgentResponse(
        intent=intent_map.get(request.kind, AgentIntent.UNSUPPORTED),
        answer=public.message,
        data=public.model_dump(mode="json"),
        status=status_map[public.status],
        threadId=thread_id,
        pendingQuestion=public.message if public.status == "needs_input" else None,
        metadata={
            "graphVersion": "v4",
            "requestKind": request.kind,
            "trace": state["trace"].model_dump(mode="json"),
        },
    )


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
