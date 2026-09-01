"""Data contracts shared by the Agent API, router, tools, and graph."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class AgentIntent(StrEnum):
    """The only user intents supported by the first Agent slice."""

    NOTICE_LIST = "notice_list"
    PLANNER_LIST = "planner_list"
    UNSUPPORTED = "unsupported"


class AgentQueryRequest(BaseModel):
    """Request body accepted by ``POST /v1/agent/query``."""

    question: str

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("question must not be blank")
        return normalized


class PlannerRange(BaseModel):
    """An inclusive, timezone-aware range sent to the Java calendar APIs."""

    start: datetime
    end: datetime

    @field_validator("start", "end")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("planner range must use a timezone-aware datetime")
        return value

    @model_validator(mode="after")
    def validate_order(self) -> "PlannerRange":
        if self.end < self.start:
            raise ValueError("planner range end must not be before start")
        return self


class LLMRouteDecision(BaseModel):
    """Strict structured output schema exposed to the LLM router."""

    intent: AgentIntent


class RouteDecision(BaseModel):
    """Router result plus its provenance for debugging and evaluation."""

    intent: AgentIntent
    source: Literal["llm", "fallback"] = "llm"


class AgentResponse(BaseModel):
    """Stable response envelope returned to the frontend."""

    intent: AgentIntent
    tool: str | None = None
    answer: str
    data: Any | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
