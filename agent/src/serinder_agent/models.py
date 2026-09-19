"""v3 Agent의 API 및 도구 경계에서 사용하는 Pydantic 데이터 계약."""

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class AgentIntent(StrEnum):
    """질문의 큰 의도를 구분할 때 사용하는 enum"""

    NOTICE_LIST = "notice_list"
    NOTICE_SEARCH = "notice_search"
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
    """POST /agent/query가 받는 새 질문 또는 HITL resume 요청."""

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


class ToolCallSpec(BaseModel):
    """도구 호출 한 건"""

    tool: ToolName
    operation: ToolOperation
    args: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)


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
    evidence: list[dict[str, Any]] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)
