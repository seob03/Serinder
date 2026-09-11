"""Graph v1/v2 선택을 한 곳에서 관리하는 실행 facade."""

from __future__ import annotations

from typing import Any, Literal

from .graph import run_agent
from .graph_v2 import run_agent_v2


async def run_agent_version(
    graph_version: Literal["v1", "v2"],
    question: str,
    cookie: str,
    client,
    **kwargs: Any,
):
    """채팅방에 저장된 그래프 버전으로 Agent를 실행한다."""

    if graph_version == "v2":
        return await run_agent_v2(question, cookie, client, **kwargs)
    return await run_agent(question, cookie, client, **kwargs)


__all__ = ["run_agent_version"]
