"""Data contracts shared by the Agent API, router, tools, and graph."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator


class AgentIntent(StrEnum):
    """User-facing intent categories used by the graph router."""

    NOTICE_LIST = "notice_list"
    NOTICE_SEARCH = "notice_search"
    NOTICE_DETAIL = "notice_detail"
    PLANNER_LIST = "planner_list"
    DEADLINE_SUMMARY = "deadline_summary"
    SCHEDULE_ANALYSIS = "schedule_analysis"
    TODO_CREATE = "todo_create"
    TODO_UPDATE = "todo_update"
    TODO_DELETE = "todo_delete"
    SCHEDULE_MUTATION = "schedule_mutation"
    COMPOSITE_READ = "composite_read"
    UNSUPPORTED = "unsupported"


class ToolName(StrEnum):
    """Stable tool identifiers used in ToolCallSpec and trace metadata."""

    ACADEMIC_LIST = "academic_list"
    ACADEMIC_SEARCH = "academic_search"
    ACADEMIC_DETAIL = "academic_detail"
    COURSE_CONTEXT = "course_context"
    PLANNER_QUERY = "planner_query"
    DEADLINE_SUMMARY = "deadline_summary"
    SCHEDULE_ANALYSIS = "schedule_analysis"
    SYNC_STATUS = "sync_status"
    TODO_RESOLVE = "todo_resolve"
    TODO_MUTATION = "todo_mutation"
    SCHEDULE_MUTATION = "schedule_mutation"


class ToolOperation(StrEnum):
    """Operations accepted by the fixed tool catalog."""

    LIST = "list"
    SEARCH = "search"
    DETAIL = "detail"
    RESOLVE = "resolve"
    QUERY = "query"
    SUMMARIZE = "summarize"
    ANALYZE = "analyze"
    STATUS = "status"
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    PLACE = "place"
    MOVE = "move"
    RESIZE = "resize"
    REMOVE = "remove"


class AgentQueryRequest(BaseModel):
    """Request body accepted by POST /v1/agent/query."""

    question: str
    thread_id: str | None = Field(default=None, alias="threadId")
    resume: Any | None = None

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("question must not be blank")
        return normalized


class IntentPlan(BaseModel):
    """Structured intent, slots, and constraints proposed by the router."""

    intent: AgentIntent
    tool_candidates: list[str] = Field(
        default_factory=list,
        alias="toolCandidates",
        validation_alias=AliasChoices("toolCandidates", "tool_candidates", "operations"),
    )
    # A CRUD/action operation is explicit so Tool-CRAG never guesses ``create``.
    operation: ToolOperation | None = None
    slots: dict[str, Any] = Field(default_factory=dict)
    constraints: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(default=None, ge=0, le=1)
    source: Literal["llm", "fallback"] = "fallback"

    model_config = ConfigDict(populate_by_name=True)

    @property
    def operations(self) -> list[str]:
        """Backward-compatible read-only alias for older integrations."""

        return self.tool_candidates


class ToolCallSpec(BaseModel):
    """One planned call to a fixed tool."""

    tool: ToolName
    operation: ToolOperation
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)


class ToolPlan(BaseModel):
    """Ordered tool calls selected by Tool-CRAG."""

    calls: list[ToolCallSpec] = Field(default_factory=list)


class PendingAction(BaseModel):
    """Serializable action draft retained while waiting for the user."""

    kind: Literal["fields", "selection", "approval"]
    question: str
    tool_plan: ToolPlan = Field(default_factory=ToolPlan)
    payload: dict[str, Any] = Field(default_factory=dict)


class ValidationResult(BaseModel):
    """Deterministic contract validation result."""

    allowed: bool
    missing_fields: list[str] = Field(default_factory=list)
    ambiguous_fields: list[str] = Field(default_factory=list)
    reason: str | None = None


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
    """Structured output schema exposed to the LLM router."""

    intent: AgentIntent
    tool_candidates: list[str] = Field(
        default_factory=list,
        alias="toolCandidates",
        validation_alias=AliasChoices("toolCandidates", "tool_candidates", "operations"),
    )
    # For mutation intents this is the concrete action (create/update/delete).
    # Read intents leave it null; Tool-CRAG only consumes it for write tools.
    operation: ToolOperation | None = None
    slots: dict[str, Any] = Field(default_factory=dict)
    constraints: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(default=None, ge=0, le=1)

    model_config = ConfigDict(populate_by_name=True)

    def to_intent_plan(self, source: Literal["llm", "fallback"] = "llm") -> IntentPlan:
        tool_candidates = list(self.tool_candidates)
        if not tool_candidates:
            tool_candidates = {
                AgentIntent.NOTICE_LIST: [ToolName.ACADEMIC_LIST.value],
                AgentIntent.PLANNER_LIST: [ToolName.PLANNER_QUERY.value],
                AgentIntent.NOTICE_SEARCH: [ToolName.ACADEMIC_SEARCH.value],
                AgentIntent.NOTICE_DETAIL: [ToolName.ACADEMIC_DETAIL.value],
                AgentIntent.DEADLINE_SUMMARY: [
                    ToolName.PLANNER_QUERY.value,
                    ToolName.DEADLINE_SUMMARY.value,
                ],
                AgentIntent.SCHEDULE_ANALYSIS: [
                    ToolName.PLANNER_QUERY.value,
                    ToolName.SCHEDULE_ANALYSIS.value,
                ],
            }.get(self.intent, [])
            if self.intent in {AgentIntent.TODO_UPDATE, AgentIntent.TODO_DELETE}:
                tool_candidates = [
                    ToolName.TODO_RESOLVE.value,
                    ToolName.TODO_MUTATION.value,
                ]
        return IntentPlan(
            intent=self.intent,
            tool_candidates=tool_candidates,
            operation=self.operation,
            slots=self.slots,
            constraints=self.constraints,
            confidence=self.confidence,
            source=source,
        )


class HITLReinterpretRequest(BaseModel):
    """Context sent to the LLM when a user answers a HITL prompt."""

    original_question: str = Field(alias="originalQuestion")
    pending_fields: list[str] = Field(default_factory=list, alias="pendingFields")
    existing_slots: dict[str, Any] = Field(default_factory=dict, alias="existingSlots")
    user_reply: str = Field(alias="userReply")
    selected_todo: dict[str, Any] | None = Field(default=None, alias="selectedTodo")
    now: datetime | None = None

    model_config = ConfigDict(populate_by_name=True)


class HITLReinterpretation(BaseModel):
    """Structured values extracted from one natural-language HITL answer."""

    slots: dict[str, Any] = Field(default_factory=dict)
    unresolved_fields: list[str] = Field(default_factory=list, alias="unresolvedFields")
    confidence: float | None = Field(default=None, ge=0, le=1)

    model_config = ConfigDict(populate_by_name=True)


class RouteDecision(BaseModel):
    """Backward-compatible router result plus provenance."""

    intent: AgentIntent
    source: Literal["llm", "fallback"] = "llm"


class AgentResponse(BaseModel):
    """Stable response envelope returned to the frontend."""

    intent: AgentIntent
    tool: str | None = None
    answer: str
    data: Any | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    status: Literal[
        "completed",
        "needs_input",
        "awaiting_approval",
        "cancelled",
        "error",
    ] = "completed"
    thread_id: str | None = Field(default=None, alias="threadId")
    pending_question: str | None = Field(default=None, alias="pendingQuestion")
    tool_plan: ToolPlan | None = Field(default=None, alias="toolPlan")
    evidence: list[dict[str, Any]] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)
