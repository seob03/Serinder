"""FastAPI entrypoint for the Serinder LangGraph Agent."""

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
    """Make Agent flow logs visible when Uvicorn configures only its loggers."""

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
    configure_agent_logging()
    active_settings = settings or Settings()
    active_client = backend_client or BackendClient(
        active_settings.java_backend_url,
        active_settings.backend_timeout_seconds,
    )
    owns_client = backend_client is None
    active_router = router or create_question_router(active_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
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
    # One in-memory checkpointer keeps conversation threads alive until restart.
    app.state.checkpointer = MemorySaver()

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/agent/query", response_model=AgentResponse)
    async def query_agent(payload: AgentQueryRequest, request: Request) -> AgentResponse:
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
