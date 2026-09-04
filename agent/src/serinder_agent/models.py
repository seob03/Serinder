"""Agent 전체가 공유하는 Pydantic 데이터 계약.

라우터의 구조화 출력, Tool-CRAG 계획, HITL 입력, API 응답이 같은 모델을
사용한다. 이 파일은 실행 로직이 아니라 경계에서 허용할 필드와 직렬화 이름을
정의하는 스키마다.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator


class AgentIntent(StrEnum):
    """그래프 라우터가 사용하는 사용자 의도 종류."""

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
    """ToolCallSpec·trace에서 변하지 않는 도구 식별자."""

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
    """고정 도구 카탈로그가 허용하는 조회·변경 작업."""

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
    """POST /v1/agent/query가 받는 새 질문 또는 HITL resume 요청."""

    question: str
    thread_id: str | None = Field(default=None, alias="threadId")
    resume: Any | None = None

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        """빈 질문을 거부하고 앞뒤 공백을 정리한다."""

        normalized = value.strip()
        if not normalized:
            raise ValueError("question must not be blank")
        return normalized


class IntentPlan(BaseModel):
    """라우터가 제안한 intent·도구 후보·slot·제약 계획."""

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
        """이전 연동 코드가 읽는 tool_candidates 호환 별칭."""

        return self.tool_candidates


class ToolCallSpec(BaseModel):
    """고정 도구 한 건의 작업, 인자, 선행 의존성."""

    tool: ToolName
    operation: ToolOperation
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)


class ToolPlan(BaseModel):
    """Tool-CRAG가 선택한 순서 있는 도구 호출 목록."""

    calls: list[ToolCallSpec] = Field(default_factory=list)


class PendingAction(BaseModel):
    """HITL 입력·선택·승인 대기 동안 체크포인트에 남기는 초안."""

    kind: Literal["fields", "selection", "approval"]
    question: str
    tool_plan: ToolPlan = Field(default_factory=ToolPlan)
    payload: dict[str, Any] = Field(default_factory=dict)


class ValidationResult(BaseModel):
    """계약 검증 결과와 누락·모호 필드."""

    allowed: bool
    missing_fields: list[str] = Field(default_factory=list)
    ambiguous_fields: list[str] = Field(default_factory=list)
    reason: str | None = None


class PlannerRange(BaseModel):
    """Java calendar API에 전달할 inclusive timezone-aware 기간."""

    start: datetime
    end: datetime

    @field_validator("start", "end")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        """planner 경계가 timezone 없는 datetime으로 내려가지 않게 한다."""

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("planner range must use a timezone-aware datetime")
        return value

    @model_validator(mode="after")
    def validate_order(self) -> "PlannerRange":
        """종료 시각이 시작 시각보다 빠른 잘못된 범위를 거부한다."""

        if self.end < self.start:
            raise ValueError("planner range end must not be before start")
        return self


class LLMRouteDecision(BaseModel):
    """LLM function-calling 라우터가 반환해야 하는 구조화 계획."""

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
        """빈 후보 목록에 intent별 안전한 기본 도구를 보충한다."""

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
    """사용자 HITL 답변을 재해석할 때 LLM에 전달하는 안전한 문맥."""

    original_question: str = Field(alias="originalQuestion")
    pending_fields: list[str] = Field(default_factory=list, alias="pendingFields")
    existing_slots: dict[str, Any] = Field(default_factory=dict, alias="existingSlots")
    user_reply: str = Field(alias="userReply")
    selected_todo: dict[str, Any] | None = Field(default=None, alias="selectedTodo")
    now: datetime | None = None

    model_config = ConfigDict(populate_by_name=True)


class HITLReinterpretation(BaseModel):
    """자연어 HITL 답변에서 추출한 slot과 아직 남은 필드."""

    slots: dict[str, Any] = Field(default_factory=dict)
    unresolved_fields: list[str] = Field(default_factory=list, alias="unresolvedFields")
    confidence: float | None = Field(default=None, ge=0, le=1)

    model_config = ConfigDict(populate_by_name=True)


class RouteDecision(BaseModel):
    """기존 단일 intent 호출자를 위한 호환 결과와 출처."""

    intent: AgentIntent
    source: Literal["llm", "fallback"] = "llm"


class AgentResponse(BaseModel):
    """프론트엔드에 반환하는 안정적인 응답 envelope."""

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
