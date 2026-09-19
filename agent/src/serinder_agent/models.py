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
    """질문의 큰 의도를 구분할 때 사용하는 enum"""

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
    SYNC_STATUS = "sync_status"
    UNSUPPORTED = "unsupported"


class ToolName(StrEnum):
    """어떤 도구를 사용할지"""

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
    """사전에 정한 도구로 처리할 실제 상세 작업"""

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


class DateSpec(BaseModel):
    """LLM이 반환하는 날짜 의미와 로컬 resolver가 읽는 최소 계약.

    모델은 ``내일``이나 ``다음 주 금요일``을 직접 ISO 문자열로 계산하지
    않고 의미만 이 구조에 담는다. 실제 날짜 산술·달력 유효성 검사는
    ``date_resolution.resolve_date_spec``에서 서울 시간대 기준으로 수행한다.
    """

    kind: Literal["explicit", "relative_day", "relative_weekday", "week", "range"]
    # explicit 날짜는 date 문자열 또는 year/month/day 중 하나로 표현할 수 있다.
    date: str | None = None
    year: int | None = Field(default=None, ge=1, le=9999)
    month: int | None = Field(default=None, ge=1, le=12)
    day: int | None = Field(default=None, ge=1, le=31)
    day_offset: int | None = Field(default=None, alias="dayOffset")
    week_offset: int | None = Field(default=None, alias="weekOffset")
    weekday: int | None = Field(
        default=None, ge=0, le=6,
        description="요일 번호: 월요일=0, 화요일=1, 수요일=2, 목요일=3, 금요일=4, 토요일=5, 일요일=6",
    )
    start_date: str | None = Field(default=None, alias="startDate")
    end_date: str | None = Field(default=None, alias="endDate")
    time: str | None = None

    model_config = ConfigDict(populate_by_name=True)


class AgentQueryRequest(BaseModel):
    """POST /v1/agent/query가 받는 새 질문 또는 HITL resume 요청."""

    question: str # 초기 질문 쿼리
    thread_id: str | None = Field(default=None, alias="threadId") # for MemorySavor
    resume: Any | None = None # HITL로 받아온 사용자 2차 답변 저장

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        """빈 질문을 거부하고 앞뒤 공백을 정리한다."""

        normalized = value.strip()
        if not normalized:
            raise ValueError("question must not be blank")
        return normalized


class AgentThreadCreateRequest(BaseModel):
    """채팅방 생성 요청."""

    title: str | None = None
    graph_version: Literal["v1", "v2", "v3"] = Field(default="v1", alias="graphVersion")

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        """빈 제목은 자동 제목으로 처리한다."""

        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class AgentThread(BaseModel):
    """사용자에게 노출할 채팅방 요약."""

    thread_id: str = Field(alias="threadId")
    title: str
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")
    message_count: int = Field(default=0, alias="messageCount")
    graph_version: Literal["v1", "v2", "v3"] = Field(default="v1", alias="graphVersion")

    model_config = ConfigDict(populate_by_name=True)


class AgentMessage(BaseModel):
    """DB에 보존된 LangChain 메시지의 API 표현."""

    id: str
    thread_id: str = Field(alias="threadId")
    role: Literal["human", "ai", "tool"]
    content: str
    name: str | None = None
    payload: Any | None = None
    created_at: datetime = Field(alias="createdAt")

    model_config = ConfigDict(populate_by_name=True)


class IntentPlan(BaseModel):
    """라우터가 제안한 intent·도구 후보·slot·제약 계획."""

    intent: AgentIntent # 질문의 의도 분류, 위에서 정의한 ENUM 중 하나가 들어감
    tool_candidates: list[str] = Field( # LLM의 제안한 도구 후보들 갖고 있는 리스트
        default_factory=list, # 값 생략하면 기본 리스트 들어감
        alias="toolCandidates", # JSON에서는 toolCandidates 라는 이름 사용
        validation_alias=AliasChoices("toolCandidates", "tool_candidates"), # 입력으로는 2가지 이름 모두 허용
    )
    operation: ToolOperation | None = None # 작업(도구) 종류, 위에서 정의한 ENUM 사용
    mutation_domain: Literal["todo", "schedule"] | None = Field(
        default=None,
        alias="mutationDomain",
        validation_alias=AliasChoices("mutationDomain", "mutation_domain"),
    )
    slots: dict[str, Any] = Field(default_factory=dict) # 도구 사용에 필요한 단서들
    date_spec: DateSpec | None = Field(
        default=None,
        alias="dateSpec",
        validation_alias=AliasChoices("dateSpec", "date_spec"),
    )
    constraints: dict[str, Any] = Field(default_factory=dict) # 충돌 조건
    confidence: float | None = Field(default=None, ge=0, le=1) # LLM의 신뢰도 0~1
    source: Literal["llm", "fallback"] = "fallback" # LLM 결과를 받아온건지, LLM 연결 실패해서 fallback 된건지 구분 인자

    model_config = ConfigDict(populate_by_name=True)


class ToolCallSpec(BaseModel):
    """도구 호출 한 건"""

    tool: ToolName
    operation: ToolOperation
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)


class ToolPlan(BaseModel):
    """여러 호출의 묶음, ToolCallSpec의 depends_on 활용"""

    calls: list[ToolCallSpec] = Field(default_factory=list)


class PendingAction(BaseModel):
    """HITL 입력·선택·승인 대기 동안 체크포인트에 남기는 초안."""

    # fields : 필드가 부족하거나 (날짜/제목/검색어 등)
    # selection : 여러 후보가 있다던가 (비슷한 Todo 후보들)
    # approval : 승인이 필요하던가 (삭제/수정/배치 등)
    kind: Literal["fields", "selection", "approval"]

    question: str
    tool_plan: ToolPlan = Field(default_factory=ToolPlan)
    payload: dict[str, Any] = Field(default_factory=dict)


class ValidationResult(BaseModel):
    """계약 검증 결과와 누락·모호 필드."""

    # 도구 계약 검사 결과를 저장 -> CRAG가 이 결과를 보고 결정함
    allowed: bool # 도구 계약 검사 통과 여부
    missing_fields: list[str] = Field(default_factory=list) # 빠진 내용
    ambiguous_fields: list[str] = Field(default_factory=list) # 애매한 내용
    reason: str | None = None # 계약 검사 결과에 대한 이유 저장 str 형태.


class PlannerRange(BaseModel):
    """안전한 일정 조회 범위"""

    start: datetime
    end: datetime

    @field_validator("start", "end") # 2가지 필드를 검사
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
    """LLM이 출력한 JSON을 LLMRouteDecision으로 검사한 뒤에 IntentPlan으로 변환"""

    intent: AgentIntent
    tool_candidates: list[str] = Field(
        default_factory=list,
        alias="toolCandidates",
        validation_alias=AliasChoices("toolCandidates", "tool_candidates"),
    )
    # For mutation intents this is the concrete action (create/update/delete).
    # Read intents leave it null; Tool-CRAG only consumes it for write tools.
    operation: ToolOperation | None = None
    # Todo CRUD와 시간표 이동·리사이즈를 구분하는 명시적 의미 축이다.
    mutation_domain: Literal["todo", "schedule"] | None = Field(
        default=None,
        alias="mutationDomain",
        validation_alias=AliasChoices("mutationDomain", "mutation_domain"),
    )
    slots: dict[str, Any] = Field(default_factory=dict)
    date_spec: DateSpec | None = Field(
        default=None,
        alias="dateSpec",
        validation_alias=AliasChoices("dateSpec", "date_spec"),
    )
    constraints: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(default=None, ge=0, le=1)

    model_config = ConfigDict(populate_by_name=True)

    def to_intent_plan(self, source: Literal["llm", "fallback"] = "llm") -> IntentPlan:
        """빈 후보 목록에 intent별 안전한 기본 도구를 보충한다."""

        tool_candidates = list(self.tool_candidates)
        slots = _canonicalize_route_slots(self.slots)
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
            mutation_domain=self.mutation_domain,
            slots=slots,
            date_spec=self.date_spec,
            constraints=self.constraints,
            confidence=self.confidence,
            source=source,
        )


def _canonicalize_route_slots(raw_slots: dict[str, Any]) -> dict[str, Any]:
    """LLM provider별 슬롯 별칭을 실행 계약의 canonical key로 통일한다.

    의미를 새로 추론하지 않고, 구조화 출력에서 같은 값을 다른 이름으로
    반환했을 때만 canonical key를 채운다. canonical 값이 이미 있으면
    provider가 함께 보낸 별칭은 버려 충돌을 피한다.
    """

    slots = dict(raw_slots or {})
    aliases = {
        "noticeQuery": "query",
        "searchQuery": "query",
        "todo_query": "todoQuery",
        "target_query": "targetQuery",
        "todoOperation": "operation",
        "schedule_operation": "scheduleOperation",
        "unassignedOnly": "unplacedOnly",
        "unassigned_only": "unplacedOnly",
    }
    for alias, canonical in aliases.items():
        if canonical not in slots and slots.get(alias) not in (None, ""):
            slots[canonical] = slots[alias]
        if alias != canonical:
            slots.pop(alias, None)
    # Some providers model the filter as a placement enum. This is a schema
    # alias, not a semantic guess: only the known unplaced values map to True.
    if "unplacedOnly" not in slots:
        placement = str(slots.get("placement") or "").strip().casefold()
        if placement in {"unplaced", "unassigned", "unplaced_only", "unassigned_only"}:
            slots["unplacedOnly"] = True
    slots.pop("placement", None)
    return slots


class HITLReinterpretRequest(BaseModel):
    """사용자 HITL 추가 답변을 해석하기 위한 정보 클래스"""
    # 원래 질문
    original_question: str = Field(alias="originalQuestion")
    # 아직 필요한 필드
    pending_fields: list[str] = Field(default_factory=list, alias="pendingFields")
    # 이미 추출된 슬롯들
    existing_slots: dict[str, Any] = Field(default_factory=dict, alias="existingSlots")
    # 사용자의 이전 답변
    user_reply: str = Field(alias="userReply")
    # 선택된 Todo의 정보
    selected_todo: dict[str, Any] | None = Field(default=None, alias="selectedTodo")
    # 현재 시각
    now: datetime | None = None

    model_config = ConfigDict(populate_by_name=True)


class HITLReinterpretation(BaseModel):
    """사용자의 HITL 추가 답변의 해석 결과"""
    # 새로 알아낸 것
    slots: dict[str, Any] = Field(default_factory=dict)
    date_spec: DateSpec | None = Field(
        default=None,
        alias="dateSpec",
        validation_alias=AliasChoices("dateSpec", "date_spec"),
    )
    # 아직 해결되지 않은 것
    unresolved_fields: list[str] = Field(default_factory=list, alias="unresolvedFields")
    # 해석에 대한 신뢰도 0~1 값
    confidence: float | None = Field(default=None, ge=0, le=1)

    model_config = ConfigDict(populate_by_name=True)


class RouteDecision(BaseModel):
    """기존 단일 intent 호출자를 위한 호환 결과와 출처."""

    intent: AgentIntent
    source: Literal["llm", "fallback"] = "llm"


class AgentResponse(BaseModel):
    """프론트로 나가는 최종 응답 클래스"""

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
