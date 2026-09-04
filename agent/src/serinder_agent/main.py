"""Serinder Agent의 FastAPI 조립 지점.

요청에서 세션 Cookie와 thread id를 읽고, 설정된 router·backend client·MemorySaver를
그래프에 주입한다. 실제 의도 판단이나 도구 실행은 ``graph.py``/``graph_impl.py``가
담당하므로 이 파일은 HTTP 수명주기와 인증 경계에 집중한다.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.memory import MemorySaver

from .backend_client import BackendClient
from .config import Settings
from .graph import run_agent
from .models import AgentQueryRequest, AgentResponse
from .router import create_question_router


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
    router=None,
) -> FastAPI:
    """의존성을 주입한 FastAPI 앱을 만들고 종료 시 소유 client를 닫는다."""

    configure_agent_logging()
    active_settings = settings or Settings()
    active_client = backend_client or BackendClient(
        active_settings.java_backend_url,
        active_settings.backend_timeout_seconds,
    )
    owns_client = backend_client is None
    active_router = router or create_question_router(active_settings)

    # 테스트에서는 client/router를 직접 주입할 수 있고, 운영 앱만 자체 client를
    # 생성한다. 이 구분 덕분에 테스트가 실제 네트워크에 의존하지 않는다.
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """앱 수명 동안 client를 공유하고 자체 생성 client만 종료한다."""

        yield
        if owns_client:
            await active_client.aclose()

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
    app.state.router = active_router
    # MemorySaver는 thread_id별 상태를 프로세스 메모리에 보존한다. 서버 재시작
    # 뒤까지 영구 보존하려면 이 지점을 DB checkpointer로 교체하면 된다.
    app.state.checkpointer = MemorySaver()

    @app.get("/health")
    async def health() -> dict[str, str]:
        """프로세스가 요청을 받을 수 있는지 확인하는 가벼운 health endpoint."""

        return {"status": "ok"}

    @app.post("/v1/agent/query", response_model=AgentResponse)
    async def query_agent(payload: AgentQueryRequest, request: Request) -> AgentResponse:
        """브라우저 Cookie를 그래프에 전달하고 질문 또는 HITL resume을 실행한다."""

        cookie = request.headers.get("cookie", "")
        if not cookie.strip():
            raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
        return await run_agent(
            payload.question,
            cookie,
            app.state.backend_client,
            router=app.state.router,
            checkpointer=app.state.checkpointer,
            thread_id=payload.thread_id,
            resume=payload.resume,
        )

    return app


app = create_app()
