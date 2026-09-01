"""The two read-only LangChain tools exposed inside the Agent graph."""

from dataclasses import dataclass
from typing import Any

from langchain_core.tools import StructuredTool, tool

from .backend_client import BackendClient
from .date_range import resolve_planner_range


@dataclass(frozen=True)
class AgentTools:
    """Bound tools. The browser Cookie is captured at construction time."""

    get_notice_list: StructuredTool
    get_planner_items: StructuredTool


def create_agent_tools(client: BackendClient, cookie: str) -> AgentTools:
    """Create tools that cannot receive a user id or arbitrary backend path."""

    @tool("get_notice_list", description="현재 로그인 사용자의 eCampus 공지 목록을 조회합니다.")
    async def get_notice_list() -> dict[str, Any]:
        return await client.get_notice_list(cookie)

    @tool(
        "get_planner_items",
        description="질문에서 날짜 범위를 해석해 시간표 일정과 미배치 Todo를 조회합니다.",
    )
    async def get_planner_items(question: str) -> dict[str, Any]:
        planner_range = resolve_planner_range(question)
        return await client.get_planner_items(cookie, planner_range, include_completed=True)

    return AgentTools(
        get_notice_list=get_notice_list,
        get_planner_items=get_planner_items,
    )
