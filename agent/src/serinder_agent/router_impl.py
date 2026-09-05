"""자연어를 다중 도구 실행 계획으로 바꾸는 라우터 구현.

가능하면 ``with_structured_output`` LLM이 intent·toolCandidates·operation·slots를
채우고, API 키·네트워크·스키마 문제가 있으면 같은 입력을 deterministic
fallback parser가 처리한다. 두 경로 모두 최종 실행 권한은 Tool-CRAG에 있다.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, time, timedelta
from typing import Any, Protocol

from langchain_core.messages import HumanMessage, SystemMessage

from .config import Settings
from .date_range import SEOUL, resolve_planner_range
from .models import (
    AgentIntent,
    HITLReinterpretation,
    HITLReinterpretRequest,
    IntentPlan,
    LLMRouteDecision,
    RouteDecision,
    ToolName,
    ToolOperation,
)
from .todo_resolver import clean_target_query, tokenize
from .utils import safe_error_message as _safe_error_message


logger = logging.getLogger(__name__)

# 최초 질문의 의도와 도구 후보를 뽑는 prompt. 실제 쓰기나 백엔드 접근은 하지 않는다.
ROUTER_SYSTEM_PROMPT = """
너는 Serinder 학업 도우미의 실행 계획 라우터다.
질문에서 intent, toolCandidates, operation, slots, constraints를 구조화한다.
Todo 생성·수정·삭제 요청은 operation에 각각 create·update·delete를 반드시 넣는다.
조회 요청의 operation은 null로 둔다. intent와 operation이 모순되지 않게 한다.
허용 도구는 academic_list, academic_search, academic_detail, course_context,
planner_query, deadline_summary, schedule_analysis, sync_status,
todo_resolve, todo_mutation, schedule_mutation이다.
강의계획서 시험 날짜를 읽는 assessment_dates 도구는 사용하지 않는다.
읽기는 필요한 도구를 여러 개 제안할 수 있지만, 서로 의존하는 호출은 toolCandidates 순서로 표현한다.
쓰기 요청은 실제 저장하지 말고 todo_mutation 또는 schedule_mutation 초안만 제안한다.
날짜·Todo ID·제목을 질문에 명시하지 않았으면 slots에 임의 값을 만들지 않는다.
Todo 수정·삭제는 대상 제목이나 과목 단서를 targetQuery/titleHint에 담고
todo_resolve와 todo_mutation을 함께 제안한다. 새 Todo 제목(title)과 기존 대상
제목(targetQuery)을 혼동하지 않는다.
일정이나 Todo 조회에서 과제·과목·제목처럼 실제 항목을 가리키는 한정어가
있을 때만 slots.todoQuery에 담는다. 기간, 날짜, 시간표, 일정, Todo, 미배치,
보여줘·알려줘 같은 라우팅·표현 단어는 todoQuery에 절대 넣지 않는다. 한정어가
없으면 todoQuery를 null 또는 생략한다. 예를 들어 "이번 주 시간표와 Todo"와
"이번 주 시간표에서 충돌"은 todoQuery=null이고, "9월 1일부터 9월 7일까지
과제 일정"은 todoQuery="과제", "운영체제 과제 일정"은
todoQuery="운영체제 과제"다. todoQuery는 원문을 복사한 문장이 아니라 검색할
제목·과목 단서만 반환한다.
"회의 일정 추가"처럼 새 제목과 날짜·시각을 함께 말한 요청은
intent=todo_create, operation=create로 분류하고 todo_mutation → schedule_mutation
두 도구를 순서대로 제안한다. 기존 Todo를 옮기는 요청에만 intent=schedule_mutation을 사용한다.
""".strip()

# interrupt 뒤의 짧은 답변을 원래 질문 문맥과 함께 slot으로 복원하는 prompt다.
HITL_REINTERPRET_SYSTEM_PROMPT = """
너는 Serinder 학업 도우미의 HITL 답변 재해석기다.
원래 질문, Agent가 부족하다고 판단한 필드, 기존 계획, 선택된 Todo, 사용자의 추가 답변을 함께 읽고
사용자 답변이 의미하는 값만 slots에 구조화한다.

규칙:
- pendingFields에 해당하는 값만 추출하고, 기존 계획의 내부 값은 임의로 지우지 않는다.
- "이번 주", "다음 주", "오늘", "내일" 같은 상대 기간은 now와 Asia/Seoul 기준으로 ISO 날짜/시간으로 변환한다.
- 선택된 Todo가 제공되면 그 제목·과목·날짜·시간을 문맥으로 사용한다.
- "하루 미뤄줘"처럼 상대 변경은 선택된 Todo의 기준 날짜에서 계산한다.
- Todo 내부 ID, 인증 정보, 임의의 도구 이름을 만들지 않는다.
- 답변만으로 아직 확정할 수 없는 필드는 unresolvedFields에 남긴다.
- Todo 수정 내용은 dueDate, endsAt, title, subject, allDay, color, important, folderId, completed처럼
  허용된 필드만 slots에 넣는다.
- 설명이나 문장은 만들지 말고 구조화된 slots만 반환한다.
""".strip()


class StructuredRouterModel(Protocol):
    """LangChain structured runnable이 제공해야 하는 최소 비동기 인터페이스."""

    async def ainvoke(self, messages: list[Any]) -> Any:
        """LLMRouteDecision으로 검증할 수 있는 구조화 결과를 반환한다."""


def fallback_intent_plan(question: str) -> IntentPlan:
    """LLM 없이도 로컬 개발과 provider 장애를 버티는 보수적 계획을 만든다."""

    text = question.strip().lower()
    has_notice = any(word in text for word in ("공지", "공지사항", "안내", "게시글"))
    has_planner = any(word in text for word in ("시간표", "일정", "todo", "할 일", "캘린더", "수업"))
    is_create = any(word in text for word in ("추가", "생성", "등록", "만들어", "넣어"))
    is_update = any(word in text for word in ("수정", "변경", "바꿔", "옮겨", "이동"))
    is_delete = any(word in text for word in ("삭제", "지워", "제거"))
    wants_search = any(word in text for word in ("내용", "요약", "설명", "왜", "찾아"))
    wants_detail = any(word in text for word in ("자세히", "본문", "원문", "상세"))
    wants_deadline = any(word in text for word in ("마감", "기한", "d-day", "디데이"))
    wants_analysis = any(
        word in text for word in ("빈 시간", "남는 시간", "충돌", "겹치", "배치", "시간을 짜", "계획")
    )
    wants_sync = any(word in text for word in ("동기화", "갱신", "최신"))
    slots: dict[str, Any] = {}

    # planner 관련 표현이 있으면 기본 기간을 만들되, LLM 경로와 달리 이 값은
    # fallback의 안전한 주간 기본값이다.
    if has_planner or wants_deadline or wants_analysis or is_create or is_update or is_delete:
        planner_range = resolve_planner_range(question)
        slots.update(
            {
                "from": planner_range.start.isoformat(),
                "to": planner_range.end.isoformat(),
            }
        )

    item_id = _extract_identifier(question, "todo")
    if item_id:
        slots["itemId"] = item_id
        slots["todoId"] = item_id
    course_id = _extract_uuid_after_word(question, "course")
    if course_id:
        slots["courseId"] = course_id

    # 변경 intent는 도구 이름뿐 아니라 CRUD operation까지 함께 반환해야 CRAG가
    # 삭제를 create로 오해하지 않는다.
    if is_delete:
        target_query = _extract_target_query(question)
        if target_query:
            slots["targetQuery"] = target_query
        return IntentPlan(
            intent=AgentIntent.TODO_DELETE,
            tool_candidates=[ToolName.TODO_RESOLVE.value, ToolName.TODO_MUTATION.value],
            operation=ToolOperation.DELETE,
            slots=slots,
            source="fallback",
        )
    if is_update:
        target_query = _extract_target_query(question)
        if target_query:
            slots["targetQuery"] = target_query
        changed_title = _extract_title(question)
        if changed_title:
            slots["title"] = changed_title
        if any(word in text for word in ("시간표", "배치", "옮겨", "이동")):
            return IntentPlan(
                intent=AgentIntent.SCHEDULE_MUTATION,
                tool_candidates=[
                    ToolName.PLANNER_QUERY.value,
                    ToolName.SCHEDULE_ANALYSIS.value,
                    ToolName.SCHEDULE_MUTATION.value,
                ],
                operation=ToolOperation.MOVE,
                slots=slots,
                source="fallback",
            )
        return IntentPlan(
            intent=AgentIntent.TODO_UPDATE,
            tool_candidates=[ToolName.TODO_RESOLVE.value, ToolName.TODO_MUTATION.value],
            operation=ToolOperation.UPDATE,
            slots=slots,
            source="fallback",
        )
    if is_create:
        title = _extract_title(question)
        if title:
            slots["title"] = title
        planner_range = resolve_planner_range(question)
        schedule_slots = _extract_schedule_slots(question, planner_range)
        slots.update(schedule_slots)
        if schedule_slots.get("date"):
            slots["dueDate"] = schedule_slots["date"]
        schedule_requested = _schedule_requested(text) or bool(schedule_slots.get("start"))
        if wants_analysis or "시간표" in text:
            return IntentPlan(
                intent=AgentIntent.TODO_CREATE,
                tool_candidates=[
                    ToolName.PLANNER_QUERY.value,
                    ToolName.SCHEDULE_ANALYSIS.value,
                    ToolName.TODO_MUTATION.value,
                    ToolName.SCHEDULE_MUTATION.value,
                ],
                operation=ToolOperation.CREATE,
                slots=slots,
                source="fallback",
            )
        if schedule_requested:
            return IntentPlan(
                intent=AgentIntent.TODO_CREATE,
                tool_candidates=[ToolName.TODO_MUTATION.value, ToolName.SCHEDULE_MUTATION.value],
                operation=ToolOperation.CREATE,
                slots=slots,
                source="fallback",
            )
        return IntentPlan(
            intent=AgentIntent.TODO_CREATE,
            tool_candidates=[ToolName.TODO_MUTATION.value],
            operation=ToolOperation.CREATE,
            slots=slots,
            source="fallback",
        )

    # 읽기 질문은 공지·planner 도구 후보를 각각 추가한 뒤 composite intent로 묶는다.
    tool_candidates: list[str] = []
    if has_notice:
        if wants_detail and _extract_notice_identifier(question):
            tool_candidates.append(ToolName.ACADEMIC_DETAIL.value)
        elif wants_search:
            tool_candidates.append(ToolName.ACADEMIC_SEARCH.value)
            query = _extract_notice_query(question)
            if query:
                slots["query"] = query
        else:
            tool_candidates.append(ToolName.ACADEMIC_LIST.value)
    if has_planner:
        tool_candidates.append(ToolName.PLANNER_QUERY.value)
        todo_query = _extract_planner_query(question)
        if todo_query:
            slots["todoQuery"] = todo_query
        if wants_deadline:
            tool_candidates.append(ToolName.DEADLINE_SUMMARY.value)
        if wants_analysis:
            tool_candidates.append(ToolName.SCHEDULE_ANALYSIS.value)
    if wants_sync and not tool_candidates:
        tool_candidates.append(ToolName.SYNC_STATUS.value)

    if not tool_candidates:
        return IntentPlan(intent=AgentIntent.UNSUPPORTED, source="fallback")
    if len(tool_candidates) > 1:
        intent = AgentIntent.COMPOSITE_READ
    elif tool_candidates[0] == ToolName.ACADEMIC_SEARCH.value:
        intent = AgentIntent.NOTICE_SEARCH
    elif tool_candidates[0] == ToolName.ACADEMIC_DETAIL.value:
        intent = AgentIntent.NOTICE_DETAIL
    elif tool_candidates[0] == ToolName.PLANNER_QUERY.value:
        if wants_deadline:
            intent = AgentIntent.DEADLINE_SUMMARY
        elif wants_analysis:
            intent = AgentIntent.SCHEDULE_ANALYSIS
        else:
            intent = AgentIntent.PLANNER_LIST
    else:
        intent = AgentIntent.NOTICE_LIST
    return IntentPlan(intent=intent, tool_candidates=tool_candidates, slots=slots, source="fallback")


def fallback_route_question(question: str) -> AgentIntent:
    """이전 호출자가 사용할 대표 intent만 반환한다."""

    return fallback_intent_plan(question).intent


def route_question(question: str) -> AgentIntent:
    """테스트·오프라인 호출용 동기 호환 helper."""

    return fallback_route_question(question)


_PLANNER_QUERY_NOISE = {
    "내가", "해야", "해야할", "해야하는", "할", "일", "것", "것들",
    "전체", "모든", "모두", "다", "전부", "관련", "있는", "중", "만",
    "보여줘", "보여", "알려줘", "알려", "확인", "확인해", "불러줘", "불러",
    "목록", "리스트", "기준", "순서", "마감", "기한", "이번", "다음", "지난",
    "저번", "주", "오늘", "내일", "모레", "시간표", "일정", "캘린더", "와", "과", "및",
    "에서", "에", "으로", "로", "미배치", "배치", "공지", "공지사항",
}

# LLM이 반환한 ``todoQuery``를 실행 직전에 검사할 때만 사용하는 안전장치다.
# 원문에서 제목을 다시 추출하지 않고, 조회 범위·라우팅 표현이 검색어로
# 새어 나간 경우만 제거한다. 실제 과목·Todo 의미 판단은 LLM이 담당한다.
_LLM_PLANNER_QUERY_NOISE = _PLANNER_QUERY_NOISE | {
    "공지", "공지사항", "미배치", "배치", "조회", "기간", "날짜", "시간", "시각",
    "빠른", "순서", "이번주", "다음주", "지난주", "저번주", "까지", "부터", "사이",
    "에서", "에", "으로", "로", "하나", "한개", "항목", "항목들",
}


def _extract_planner_query(question: str) -> str | None:
    """planner 질문에서 선택적인 Todo·과목 한정어를 추출한다.

    일정·Todo·할 일처럼 planner 명사가 나오기 전의 텍스트만 사용해, 단순 기간
    질문이 유효한 결과를 잘못 걸러내지 않도록 보수적으로 동작한다.
    """

    match = re.search(r"(?P<qualifier>.+?)\s*(?:일정|todo|할\s*일)", question, flags=re.IGNORECASE)
    if not match:
        return None
    candidate = match.group("qualifier")
    candidate = re.sub(r"(?:이번|다음|지난|저번)\s*주|오늘|내일|모레", " ", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"(?:시간표|캘린더|일정)\s*(?:와|과|및)", " ", candidate)
    candidate = re.sub(r"[·,/|]+", " ", candidate)
    tokens = [token for token in tokenize(candidate) if token not in _PLANNER_QUERY_NOISE]
    if not tokens:
        return None
    return " ".join(tokens)


def _normalize_llm_planner_query(value: Any) -> str | None:
    """LLM Todo 검색어에서 명백한 기간·라우팅 단어만 제거한다.

    이 함수는 질문을 보고 새로운 검색어를 추론하지 않는다. LLM이 이미
    반환한 값에 날짜 범위나 ``시간표에서`` 같은 구조적 표현이 섞였을 때만
    계약 위반을 막는 최종 guardrail로 동작한다.
    """

    text = re.sub(r"20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}", " ", str(value or ""))
    text = re.sub(
        r"(?:20\d{2}\s*년\s*)?\d{1,2}\s*월\s*\d{1,2}\s*일?",
        " ",
        text,
    )
    text = re.sub(r"(?:부터|까지|사이|기간|조회|범위)", " ", text)
    cleaned: list[str] = []
    for token in tokenize(text):
        normalized = re.sub(r"(?:와|과|및|에서|으로|로|에|만|을|를|이|가|은|는)$", "", token)
        # Remove a particle only when the resulting base is an explicit
        # structural word; a real course/title such as ``수학과`` must survive.
        if not normalized or token in _LLM_PLANNER_QUERY_NOISE or normalized in _LLM_PLANNER_QUERY_NOISE:
            continue
        # A token made only of a date fragment should never become a title filter.
        if re.fullmatch(r"\d{1,2}(?:월|일)", normalized):
            continue
        cleaned.append(token)
    return " ".join(dict.fromkeys(cleaned)) or None


def supplement_intent_plan(plan: IntentPlan, question: str) -> IntentPlan:
    """LLM 계획은 의미를 유지하고, fallback 계획만 로컬 parser로 보충한다.

    ``source=llm``에서는 명시 날짜 경계의 객관적 canonicalization과
    ``todoQuery`` 구조어 제거만 수행한다. 제목·과목·검색어를 원문에서 다시
    추론하지 않아 LLM의 의미 판단을 로컬 parser가 덮어쓰지 않는다.
    ``source=fallback``에서만 provider 장애 대비 parser 보완을 사용한다.
    """

    # 이 단계는 intent·도구 선택을 다시 결정하지 않는다. LLM 계획은
    # 구조화된 의미를 유지하고, fallback 계획만 로컬 parser로 보완한다.
    # Fallback parsing is retained for provider 장애 경로 and safe field recovery.
    # LLM plans do not invoke it for semantic fields; missing values go through
    # the normal CRAG/HITL clarification path instead.
    inferred = fallback_intent_plan(question) if plan.source != "llm" else None
    slots = dict(plan.slots)
    candidates = set(plan.tool_candidates)
    planner_read = plan.intent in {
        AgentIntent.PLANNER_LIST,
        AgentIntent.DEADLINE_SUMMARY,
        AgentIntent.SCHEDULE_ANALYSIS,
        AgentIntent.COMPOSITE_READ,
    } or ToolName.PLANNER_QUERY.value in candidates
    if planner_read:
        if _has_explicit_planner_range(question):
            # Date boundaries are objective values, so canonicalize them even
            # when a provider echoed the current week for an explicit range.
            explicit_range = resolve_planner_range(question)
            explicit_slots = {
                "from": explicit_range.start.isoformat(),
                "to": explicit_range.end.isoformat(),
            }
            for key in ("from", "to"):
                if plan.source == "llm" or not slots.get(key):
                    previous = slots.get(key)
                    slots[key] = explicit_slots[key]
                    if plan.source == "llm" and previous != slots[key]:
                        logger.info(
                            "agent-plan stage=guardrail source=llm field=%s action=canonicalize previous=%s value=%s",
                            key,
                            repr(previous),
                            repr(slots[key]),
                        )
        elif plan.source != "llm" and inferred is not None:
            # ``resolve_planner_range`` has a current-week fallback, but that
            # default must not silently satisfy an LLM plan that intentionally
            # omitted the period. Only merge a range when fallback is active.
            for key in ("from", "to"):
                if not slots.get(key) and inferred.slots.get(key):
                    slots[key] = inferred.slots[key]
        if plan.source == "llm":
            # Never replace an LLM semantic query with the local parser's guess.
            # Only strip obvious structural leakage from the already structured value.
            if "todoQuery" in slots:
                previous_query = slots.get("todoQuery")
                normalized_query = _normalize_llm_planner_query(slots.get("todoQuery"))
                if normalized_query:
                    slots["todoQuery"] = normalized_query
                else:
                    slots.pop("todoQuery", None)
                if previous_query != slots.get("todoQuery"):
                    logger.info(
                        "agent-plan stage=guardrail source=llm field=todoQuery action=structural-clean previous=%s value=%s",
                        repr(previous_query),
                        repr(slots.get("todoQuery")),
                    )
        else:
            inferred_query = inferred.slots.get("todoQuery")
            if inferred_query:
                slots["todoQuery"] = inferred_query
            elif "todoQuery" in slots and not _has_meaningful_planner_query(slots["todoQuery"]):
                slots.pop("todoQuery", None)

    mutation = plan.intent in {
        AgentIntent.TODO_CREATE,
        AgentIntent.TODO_UPDATE,
        AgentIntent.TODO_DELETE,
        AgentIntent.SCHEDULE_MUTATION,
    }
    # A provider plan is authoritative for title/target/date/time semantics.
    # Only fallback-sourced plans receive parser-derived field recovery.
    if mutation and plan.source != "llm" and inferred is not None:
        if plan.intent is AgentIntent.TODO_CREATE:
            if slots.get("title") and _is_generic_todo_title(slots["title"]) and not inferred.slots.get("title"):
                # Some providers echo "일정 하나" as a title even though the
                # sentence contains no task name. Treat it as missing so HITL
                # requests a useful title instead of saving a placeholder.
                slots.pop("title", None)
            for key in ("title", "date", "dueDate", "start", "duration"):
                if not slots.get(key) and inferred.slots.get(key):
                    slots[key] = inferred.slots[key]
        elif plan.intent in {AgentIntent.TODO_UPDATE, AgentIntent.TODO_DELETE}:
            if not slots.get("targetQuery") and inferred.slots.get("targetQuery"):
                slots["targetQuery"] = inferred.slots["targetQuery"]
        elif plan.intent is AgentIntent.SCHEDULE_MUTATION:
            # Existing Todo moves may be routed directly to schedule_mutation;
            # recover only date/time fields that the sentence states.
            inferred_schedule = _extract_schedule_slots(question, resolve_planner_range(question))
            for key in ("date", "start", "duration"):
                if not slots.get(key) and inferred_schedule.get(key):
                    slots[key] = inferred_schedule[key]

    # A scheduled Todo uses the same date for its due date unless the model
    # explicitly supplied a different one.
    if plan.intent is AgentIntent.TODO_CREATE:
        if slots.get("date") and not slots.get("dueDate"):
            slots["dueDate"] = slots["date"]
        if slots.get("dueDate") and not slots.get("date") and ToolName.SCHEDULE_MUTATION.value in candidates:
            slots["date"] = slots["dueDate"]

    if slots == plan.slots:
        return plan
    return plan.model_copy(update={"slots": slots})


def _is_generic_todo_title(value: Any) -> bool:
    """일정 하나처럼 정보가 부족한 Todo 제목인지 확인한다."""

    compact = re.sub(r"[^\w가-힣]+", "", str(value or "")).casefold()
    return compact in {"일정", "일정하나", "일정한개", "하나", "한개", "todo", "할일"}


def _has_meaningful_planner_query(value: Any) -> bool:
    """provider가 준 planner 한정어에 실제 검색 단서가 있는지 확인한다."""

    tokens = tokenize(value)
    if not tokens:
        return False
    for token in tokens:
        # Structured output sometimes joins a conjunction to the preceding
        # routing noun (``시간표와``). Treat that as noise too.
        normalized = re.sub(r"(?:와|과|및)$", "", token)
        if normalized and normalized not in _PLANNER_QUERY_NOISE:
            return True
    return False


def _has_explicit_planner_range(question: str) -> bool:
    """질문에 날짜·요일·상대 기간이 실제로 언급됐는지 확인한다."""

    text = question.strip().lower()
    return bool(
        re.search(r"20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}", text)
        or re.search(r"(?:20\d{2}\s*년\s*)?\d{1,2}\s*월\s*\d{1,2}\s*일", text)
        or any(
            keyword in text
            for keyword in (
                "오늘", "내일", "이번 주", "이번주", "다음 주", "다음주",
                "지난 주", "지난주", "저번 주", "저번주", "요일",
            )
        )
    )


class FallbackQuestionRouter:
    """외부 provider 없이 동일한 IntentPlan 계약을 반환하는 라우터."""

    source = "fallback"

    async def plan(self, question: str) -> IntentPlan:
        """deterministic fallback 계획을 비동기 인터페이스로 반환한다."""

        return fallback_intent_plan(question)

    async def classify(self, question: str) -> RouteDecision:
        """기존 호출자를 위해 fallback 계획의 intent만 반환한다."""

        plan = await self.plan(question)
        return RouteDecision(intent=plan.intent, source="fallback")


class LLMQuestionRouter:
    """LLM에 strict 다중 도구 계획을 요청하고 실패 시 fallback으로 전환한다."""

    source = "llm"

    def __init__(
        self,
        model: StructuredRouterModel,
        fallback: FallbackQuestionRouter | None = None,
        reinterpret_model: StructuredRouterModel | None = None,
    ):
        """route용 runnable과 HITL 재해석용 runnable을 분리해 보관한다."""

        self._model = model
        self._fallback = fallback or FallbackQuestionRouter()
        # The two calls have different structured-output schemas. Keep a
        # separate runnable so HITL replies cannot be parsed as route plans.
        self._reinterpret_model = reinterpret_model or model

    async def plan(self, question: str) -> IntentPlan:
        """최초 질문을 route schema로 구조화하고 출처를 기록한다."""

        try:
            raw = await self._model.ainvoke(
                [
                    SystemMessage(content=ROUTER_SYSTEM_PROMPT),
                    HumanMessage(content=question),
                ]
            )
            # structured runnable이 이미 모델을 반환할 수도 있고 dict를 반환할
            # 수도 있으므로 동일 Pydantic 계약으로 맞춘다.
            parsed = raw if isinstance(raw, LLMRouteDecision) else LLMRouteDecision.model_validate(raw)
            return parsed.to_intent_plan(source="llm")
        except Exception as exc:  # provider/network/schema errors must not break read-only flow
            logger.warning(
                "LLM plan failed; using fallback classifier: errorType=%s error=%s",
                type(exc).__name__,
                _safe_error_message(exc),
            )
            return await self._fallback.plan(question)

    async def reinterpret(self, request: HITLReinterpretRequest) -> HITLReinterpretation:
        """중단된 계획 문맥과 HITL 답변을 함께 읽어 구조화한다."""

        # 원래 plan과 사용자의 짧은 보충 답변을 함께 보내야 "이번 주" 같은
        # 표현이 어떤 필드에 들어갈지 모델이 판단할 수 있다.
        raw = await self._reinterpret_model.ainvoke(
            [
                SystemMessage(content=HITL_REINTERPRET_SYSTEM_PROMPT),
                HumanMessage(
                    content=request.model_dump_json(
                        by_alias=True,
                        exclude_none=True,
                    )
                ),
            ]
        )
        parsed = raw if isinstance(raw, HITLReinterpretation) else HITLReinterpretation.model_validate(raw)
        visible_slots = {
            key: value
            for key, value in parsed.slots.items()
            if key not in {"itemId", "todoId", "_selectedTodoId"}
        }
        logger.info(
            "agent-hitl stage=reinterpret result=success fields=%s unresolved=%s slots=%s",
            request.pending_fields,
            parsed.unresolved_fields,
            visible_slots,
        )
        return parsed

    async def classify(self, question: str) -> RouteDecision:
        """새 다중 도구 계획에서 기존 단일 intent 결과만 추출한다."""

        plan = await self.plan(question)
        return RouteDecision(intent=plan.intent, source=plan.source)


def _agent_model_kwargs(settings: Settings) -> dict[str, Any]:
    """설정된 Agent 모델에 맞는 provider 인자를 만든다.

    GPT-5.6은 명시적인 reasoning budget을 제공한다. 라우터는 작은 계획만
    추출하므로 ``none``으로 latency를 낮추고 reasoning 경로에 sampling 전용
    파라미터를 보내지 않는다.
    """

    kwargs: dict[str, Any] = {
        "api_key": settings.openai_api_key,
        "model": settings.openai_agent_model,
    }
    if settings.openai_agent_model.lower().startswith("gpt-5.6"):
        kwargs["reasoning_effort"] = "none"
    else:
        # GPT-4.x and other non-GPT-5.6 overrides retain deterministic routing.
        kwargs["temperature"] = 0
    return kwargs


def _extract_notice_query(question: str) -> str | None:
    """공지 검색 후보에서 검색어 부분만 추려낸다."""

    candidate = _extract_title(question)
    if candidate:
        return candidate
    words = [word for word in re.findall(r"[\w가-힣]+", question) if word not in {"공지", "공지사항", "알려줘", "보여줘"}]
    return " ".join(words) or None


def _extract_identifier(question: str, prefix: str) -> str | None:
    """문장 안의 UUID형 식별자를 찾아 내부 slot에 넣을 후보를 반환한다."""

    match = re.search(rf"{prefix}[-_ ]?([0-9a-f]{{8}}(?:-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}})", question, flags=re.IGNORECASE)
    return match.group(1) if match else None


def _extract_uuid_after_word(question: str, word: str) -> str | None:
    """특정 단어 뒤에 적힌 UUID를 읽는다."""

    match = re.search(rf"{word}\s*(?:id|아이디)?\s*[:=]?\s*([0-9a-f]{{8}}(?:-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}})", question, flags=re.IGNORECASE)
    return match.group(1) if match else None


def _extract_notice_identifier(question: str) -> str | None:
    """공지 또는 notice 키워드 뒤의 UUID를 찾는다."""

    return _extract_uuid_after_word(question, "notice") or _extract_uuid_after_word(question, "공지")


def _extract_target_query(question: str) -> str | None:
    """새 수정 제목과 기존 Todo 대상 단서를 분리해 추출한다."""

    text = question.strip()
    # In "운영체제 과제 제목을 복습으로 바꿔줘", the target is the prefix.
    title_change = re.search(r"(.+?)\s*(?:제목|이름)\s*(?:을|를)?\s*.+?(?:로|으로)\s*(?:바꿔|변경|수정)", text)
    if title_change:
        text = title_change.group(1)
    text = re.sub(
        r"(?:삭제|지워|제거|수정|변경|바꿔|바꾸|옮겨|이동|해줘|해주세요|줘|주세요)\s*$",
        "",
        text,
        flags=re.IGNORECASE,
    )
    # Remove an optional leading Todo marker, but leave the human title intact.
    text = re.sub(r"^(?:todo|할\s*일)\s*", "", text, flags=re.IGNORECASE)
    text = clean_target_query(text)
    return text or None


# The fallback parser is deliberately kept deterministic so local development
# still understands a scheduled Todo when the provider router is unavailable.
_WEEKDAY_OFFSETS = {
    "월": 0,
    "화": 1,
    "수": 2,
    "목": 3,
    "금": 4,
    "토": 5,
    "일": 6,
}


def _extract_title(question: str) -> str | None:
    """작업·날짜·시간 문맥을 제거하고 Todo 제목만 추출한다."""

    text = question.strip()
    title_change = re.search(
        r"(?:제목|이름)\s*(?:을|를)?\s*(?P<title>.+?)\s*(?:로|으로)\s*(?:바꿔|변경|수정)",
        text,
        flags=re.IGNORECASE,
    )
    if title_change:
        candidate = title_change.group("title").strip(" .,!?\"")
        return candidate or None
    if not re.search(r"(?:todo|할\s*일)", text, flags=re.IGNORECASE) and not re.search(
        r"(?:추가|생성|등록|만들어|넣어)\s*(?:해줘|해주세요|줘|주세요)?\s*$", text
    ):
        return None
    candidate = re.sub(
        r"\s*(?:추가|생성|등록|만들어|넣어|작성)\s*(?:해줘|해주세요|줘|주세요)?\s*$",
        "",
        text,
        flags=re.IGNORECASE,
    )
    candidate = re.sub(r"(?:todo|할\s*일)", "", candidate, flags=re.IGNORECASE)
    candidate = re.sub(
        r"(?:오늘|내일|모레)(?:에)?|(?:(?:이번|다음|지난|저번)\s*주)?\s*(?:월|화|수|목|금|토|일)요일(?:에)?",
        "",
        candidate,
    )
    candidate = re.sub(
        r"(?:오전|오후|am|pm)?\s*\d{1,2}(?:시|:\s*\d{1,2})\s*(?:\d{1,2}\s*분)?(?:에)?",
        "",
        candidate,
        flags=re.IGNORECASE,
    )
    candidate = re.sub(r"\s*(?:일정|시간표|캘린더)(?:에|으로|로)?\s*$", "", candidate)
    candidate = re.sub(r"\s+", " ", candidate).strip(" .,!?-")
    candidate = re.sub(r"(?:을|를)$", "", candidate).strip()
    # "일정 하나 추가해줘" describes a slot, not a useful Todo title.
    # Leave title collection to HITL instead of persisting a generic label.
    compact = re.sub(r"[^\w가-힣]+", "", candidate).casefold()
    if compact in {"일정", "일정하나", "일정한개", "하나", "한개", "todo", "할일"}:
        return None
    return candidate or None


def _schedule_requested(text: str) -> bool:
    """질문이 Todo 생성과 함께 시간표 배치까지 요구하는지 확인한다."""

    return any(
        phrase in text
        for phrase in (
            "일정에",
            "일정으로",
            "시간표에",
            "시간표로",
            "캘린더에",
            "배치해",
            "스케줄에",
        )
    )


def _extract_schedule_slots(question: str, planner_range) -> dict[str, Any]:
    """생략된 값을 임의 생성하지 않고 날짜·시작 시각만 추출한다."""

    text = question.strip().lower()
    target_date: date | None = None
    explicit_date = re.search(r"(?P<month>\d{1,2})월\s*(?P<day>\d{1,2})일", text)
    iso_date = re.search(r"(?P<iso>20\d{2}-\d{1,2}-\d{1,2})", text)
    weekday = re.search(
        r"(?:(?P<week>이번\s*주|다음\s*주|지난\s*주|저번\s*주)\s*)?(?P<day_name>[월화수목금토일])요일",
        text,
    )
    if iso_date:
        target_date = date.fromisoformat(iso_date.group("iso"))
    elif explicit_date:
        target_date = date(
            planner_range.start.year,
            int(explicit_date.group("month")),
            int(explicit_date.group("day")),
        )
    elif weekday:
        # resolve_planner_range already selects the requested relative week.
        monday = planner_range.start.date() - timedelta(days=planner_range.start.weekday())
        target_date = monday + timedelta(days=_WEEKDAY_OFFSETS[weekday.group("day_name")])
    elif "오늘" in text:
        target_date = planner_range.start.date()
    elif "내일" in text:
        # ``planner_range`` already resolves relative words such as "내일".
        target_date = planner_range.start.date()

    result: dict[str, Any] = {}
    if target_date:
        result["date"] = target_date.isoformat()

    clock = re.search(
        r"(?P<ampm>오전|오후|am|pm)?\s*(?P<hour>\d{1,2})(?:시|:\s*(?P<colon_minute>\d{1,2}))\s*(?:(?P<minute>\d{1,2})\s*분)?",
        text,
        flags=re.IGNORECASE,
    )
    if not clock or not target_date:
        return result
    hour = int(clock.group("hour"))
    minute = int(clock.group("minute") or clock.group("colon_minute") or 0)
    ampm = (clock.group("ampm") or "").lower()
    if ampm in {"오후", "pm"} and hour < 12:
        hour += 12
    if ampm in {"오전", "am"} and hour == 12:
        hour = 0
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return result
    result["start"] = datetime.combine(target_date, time(hour, minute), tzinfo=SEOUL).isoformat()
    result["duration"] = 60
    return result
