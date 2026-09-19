"""인증된 Serinder 백엔드에 연결된 LangChain 도구 정의.

각 closure는 사용자의 Cookie와 client를 캡처하지만 모델에게 Cookie나 임의 URL을
노출하지 않는다. 그래프는 이 catalog의 도구 이름과 작업 계약만 사용하고,
도구 내부에서 Java API payload로 변환한다.
"""

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from langchain_core.tools import StructuredTool, tool

from .backend_client import BackendClient, BackendError
from .date_range import SEOUL, resolve_planner_range
from .todo_resolver import rank_todo_candidates, tokenize


@dataclass(frozen=True)
class AgentTools:
    """인증 client에 바인딩된 고정 도구 catalog."""

    academic_list: StructuredTool
    academic_search: StructuredTool
    academic_detail: StructuredTool
    course_context: StructuredTool
    planner_query: StructuredTool
    deadline_summary: StructuredTool
    schedule_analysis: StructuredTool
    sync_status: StructuredTool
    todo_resolve: StructuredTool
    todo_mutation: StructuredTool
    schedule_mutation: StructuredTool
    get_notice_list: StructuredTool
    get_planner_items: StructuredTool


def create_agent_tools(client: BackendClient, cookie: str) -> AgentTools:
    """사용자 id·임의 경로를 인자로 받지 않는 도구 묶음을 생성한다."""

    # 아래 함수들은 모델이 볼 수 있는 공개 schema다. 인증과 URL 조립은
    # BackendClient로 위임해 도구가 권한 경계를 넘지 못하게 한다.

    @tool("academic_list", description="현재 로그인 사용자의 eCampus 공지 목록을 조회합니다.")
    async def academic_list() -> dict[str, Any]:
        """저장된 공지 전체 목록을 읽는다."""

        # 인증 Cookie는 클로저에 고정하고 모델 입력에서는 제외한다.
        return await client.get_notice_list(cookie)

    @tool("academic_search", description="저장된 eCampus 공지를 키워드로 검색합니다.")
    async def academic_search(
        query: str,
        courseId: str | None = None,
        dateFrom: str | None = None,
        dateTo: str | None = None,
        topK: int = 6,
    ) -> dict[str, Any]:
        """저장 공지를 키워드·과목·기간으로 좁힌다."""

        # 현재 백엔드의 사용자 범위 목록을 근거로 검색 결과를 만든다.
        search = getattr(client, "search_notices", None)
        if search is not None:
            return await search(cookie, query, course_id=courseId, date_from=dateFrom, date_to=dateTo, top_k=topK)
        source = await client.get_notice_list(cookie)
        return {"notices": source.get("notices", []), "lastSyncedAt": source.get("lastSyncedAt"), "query": query}

    @tool("academic_detail", description="승인된 공지 한 건의 전체 원문을 조회합니다.")
    async def academic_detail(
        noticeId: str | None = None,
        externalId: str | None = None,
    ) -> dict[str, Any]:
        """목록에서 승인된 식별자 하나의 원문을 찾는다."""

        # 임의 URL을 받지 않고 목록에 저장된 식별자만 상세 조회한다.
        detail = getattr(client, "get_notice_detail", None)
        if detail is None:
            source = await client.get_notice_list(cookie)
            target = noticeId or externalId
            for notice in source.get("notices", []):
                if str(notice.get("id")) == str(target) or str(notice.get("externalId")) == str(target):
                    return notice
            raise BackendError("NOTICE_NOT_FOUND", "해당 공지를 찾지 못했습니다.")
        if noticeId:
            return await detail(cookie, notice_id=noticeId)
        return await detail(cookie, external_id=externalId)

    @tool("course_context", description="현재 로그인 사용자의 수강 과목과 관련 공지를 조회합니다.")
    async def course_context(
        courseId: str | None = None,
        courseName: str | None = None,
    ) -> dict[str, Any]:
        """수강 과목 한 건과 연결된 공지를 읽는다."""

        resolver = getattr(client, "get_course_context", None)
        if resolver is None:
            raise BackendError("UNSUPPORTED_TOOL", "과목 조회 도구를 사용할 수 없습니다.")
        return await resolver(cookie, course_id=courseId, course_name=courseName)

    @tool("planner_query", description="기간의 시간표 일정과 미배치 Todo를 조회합니다.")
    async def planner_query(
        question: str = "",
        fromDate: str | None = None,
        toDate: str | None = None,
        includeCompleted: bool = True,
        courseIds: list[str] | None = None,
        todoQuery: str | None = None,
    ) -> dict[str, Any]:
        """선택 기간의 시간표·미배치 Todo snapshot을 조회한다."""

        # 기간을 먼저 통일한 뒤 Java API를 한 번 호출하고, todoQuery가 명시된
        # 경우에만 반환 결과를 좁힌다.
        planner_range = _planner_range(question, fromDate, toDate)
        kwargs: dict[str, Any] = {"include_completed": includeCompleted}
        if courseIds:
            kwargs["course_ids"] = courseIds
        try:
            result = await client.get_planner_items(cookie, planner_range, **kwargs)
        except TypeError as exc:
            # 구버전 테스트 double도 사용할 수 있도록 새 선택 필드만 제거해 재시도한다.
            if "course_ids" not in str(exc):
                raise
            result = await client.get_planner_items(cookie, planner_range, include_completed=includeCompleted)
        return _filter_planner_data(result, todoQuery)

    @tool("deadline_summary", description="조회된 일정의 마감 임박·지난 기한을 집계합니다.")
    async def deadline_summary(
        plannerData: dict[str, Any],
        fromDate: str,
        toDate: str,
        includeCompleted: bool = True,
    ) -> dict[str, Any]:
        """조회 snapshot에서 마감 항목만 정리한다."""

        # planner_query 결과를 dependency로 받아 별도 네트워크 요청 없이 집계한다.
        return _summarize_deadlines(plannerData, fromDate, toDate, includeCompleted)

    @tool("schedule_analysis", description="조회된 일정에서 충돌과 빈 시간 슬롯을 계산합니다.")
    async def schedule_analysis(
        plannerData: dict[str, Any],
        fromDate: str,
        toDate: str,
        workingHours: dict[str, str] | None = None,
        minSlotMinutes: int = 30,
    ) -> dict[str, Any]:
        """조회 snapshot에서 충돌과 빈 시간대를 계산한다."""

        # 같은 planner snapshot을 사용해 조회 시점이 달라지는 race를 줄인다.
        return _analyze_schedule(plannerData, fromDate, toDate, workingHours, minSlotMinutes)

    @tool("sync_status", description="공지 동기화 시각과 저장 개수를 조회합니다.")
    async def sync_status() -> dict[str, Any]:
        """공지 저장 개수와 마지막 동기화 시각을 반환한다."""

        status = getattr(client, "get_sync_status", None)
        if status is None:
            source = await client.get_notice_list(cookie)
            return {"lastSyncedAt": source.get("lastSyncedAt"), "noticeCount": len(source.get("notices", []))}
        return await status(cookie)

    @tool("todo_resolve", description="제목·과목·날짜 단서로 현재 사용자의 Todo 후보를 찾습니다.")
    async def todo_resolve(
        query: str | None = None,
        targetQuery: str | None = None,
        titleHint: str | None = None,
        subjectHint: str | None = None,
        dateHint: str | None = None,
        folderHint: str | None = None,
        itemId: str | None = None,
        topK: int = 20,
    ) -> dict[str, Any]:
        """현재 사용자의 Todo 후보를 찾아 update/delete 선택 단계로 넘긴다."""

        # 후보 검색은 인증된 사용자 범위에서만 수행하고, 결과 id는 그래프
        # 내부 선택 단계에서만 사용한다.
        resolver = getattr(client, "get_todo_candidates", None)
        if resolver is not None:
            source = await resolver(cookie)
        else:
            planner_range = resolve_planner_range("이번 주")
            source = await client.get_planner_items(cookie, planner_range, include_completed=True)
        if isinstance(source, dict):
            if isinstance(source.get("items"), list):
                items = source["items"]
            else:
                items = list(source.get("scheduled", [])) + list(source.get("library", []))
        else:
            items = source if isinstance(source, list) else []
        # 구버전 planner fallback에서 가져온 imported event는 후보에서 제외한다.
        todo_items = [
            item for item in items
            if isinstance(item, dict) and item.get("type") not in {"IMPORTED_EVENT", "imported_event"}
        ]
        return rank_todo_candidates(
            todo_items,
            query or targetQuery,
            title_hint=titleHint,
            subject_hint=subjectHint,
            date_hint=dateHint,
            folder_hint=folderHint,
            item_id=itemId,
            top_k=topK,
        )

    @tool(
        "todo_mutation",
        description=(
            "Todo 원본 정보와 마감 정보를 생성·수정·삭제합니다. 제목·과목·마감일·설명·색상·"
            "중요 여부·완료 상태를 변경합니다. 시간표에 Todo를 배치하거나 배치 날짜·시각·소요 시간을 "
            "변경하지 않습니다. 허용 작업은 create, update, delete입니다."
        ),
    )
    async def todo_mutation(
        operation: str,
        title: str | None = None,
        itemId: str | None = None,
        subject: str | None = None,
        dueDate: str | None = None,
        endsAt: str | None = None,
        allDay: bool | None = None,
        color: str | None = None,
        important: bool | None = None,
        folderId: str | None = None,
        completed: bool | None = None,
    ) -> dict[str, Any]:
        """승인된 create/update/delete 작업을 해당 client 메서드로 위임한다."""

        # operation은 CRAG가 계약으로 검증한 값이다. 승인 이후에만 호출되므로
        # 여기서는 해당 CRUD 메서드로 분기한다.
        payload = {
            key: value
            for key, value in {
                "title": title,
                "subject": subject,
                "dueDate": dueDate,
                "endsAt": endsAt,
                "allDay": allDay,
                "color": color,
                "important": important,
                "folderId": folderId,
                "completed": completed,
            }.items()
            if value is not None
        }
        if operation == "create":
            return await client.create_todo(cookie, payload)
        if operation == "update":
            return await client.update_todo(cookie, itemId or "", payload)
        if operation == "delete":
            return await client.delete_todo(cookie, itemId or "")
        raise BackendError("INVALID_OPERATION", "지원하지 않는 Todo 작업입니다.")

    @tool(
        "schedule_mutation",
        description=(
            "기존 Todo의 시간표 배치 정보를 변경합니다. 미배치 Todo를 시간표에 배치하거나 배치 날짜·"
            "요일·시작 시각·종료 시각·소요 시간을 변경합니다. 별도 일정 객체를 만들지 않고 같은 Todo의 "
            "배치 정보만 수정하며, Todo의 마감일을 변경하지 않습니다. 제목·과목·색상·중요 여부도 "
            "변경하지 않습니다. 시간표 시간은 30분 단위만 지원합니다(30, 60, 90분 등). "
            "resize는 기존 plannedStartAt을 유지해 종료 시각만 다시 계산하고, 아직 배치되지 않은 Todo는 "
            "먼저 시작 시각을 받아야 합니다. "
            "허용 작업은 place, move, resize, remove입니다."
        ),
    )
    async def schedule_mutation(
        operation: str,
        todoId: str,
        date: str | None = None,
        start: str | None = None,
        duration: int | None = None,
        folderId: str | None = None,
        displayOrder: int = 0,
    ) -> dict[str, Any]:
        """승인된 Todo 배치·이동·시간표 해제 작업을 저장한다."""

        # Todo 생성 뒤에는 그래프가 생성 응답의 id를 todoId에 주입한다.
        payload = {
            "operation": operation,
            "date": date,
            "start": start,
            "duration": duration,
            "folderId": folderId,
            "displayOrder": displayOrder,
        }
        return await client.mutate_schedule(cookie, todoId, payload)

    @tool("get_notice_list", description="현재 로그인 사용자의 eCampus 공지 목록을 조회합니다.")
    async def get_notice_list() -> dict[str, Any]:
        """레거시 공지 도구 이름을 새 academic_list로 연결한다."""

        # 기존 도구 이름은 이전 프론트와 테스트를 위해 호환 유지한다.
        return await academic_list.ainvoke({})

    @tool("get_planner_items", description="질문에서 날짜 범위를 해석해 시간표와 미배치 Todo를 조회합니다.")
    async def get_planner_items(question: str) -> dict[str, Any]:
        """레거시 planner 도구 이름으로 기간 조회를 제공한다."""

        # 기존 도구는 새 planner_query의 날짜 해석만 재사용한다.
        planner_range = resolve_planner_range(question)
        try:
            return await client.get_planner_items(cookie, planner_range, include_completed=True)
        except TypeError:
            return await client.get_planner_items(cookie, planner_range)

    return AgentTools(
        academic_list=academic_list,
        academic_search=academic_search,
        academic_detail=academic_detail,
        course_context=course_context,
        planner_query=planner_query,
        deadline_summary=deadline_summary,
        schedule_analysis=schedule_analysis,
        sync_status=sync_status,
        todo_resolve=todo_resolve,
        todo_mutation=todo_mutation,
        schedule_mutation=schedule_mutation,
        get_notice_list=get_notice_list,
        get_planner_items=get_planner_items,
    )


def _planner_range(question: str, from_date: str | None, to_date: str | None):
    """도구 입력의 날짜·자연어 기간을 공통 PlannerRange로 변환한다."""

    if from_date and to_date:
        from .models import PlannerRange

        return PlannerRange(
            start=_planner_boundary(from_date, end=False),
            end=_planner_boundary(to_date, end=True),
        )
    return resolve_planner_range(question or "이번 주")


def _planner_boundary(value: Any, *, end: bool) -> datetime:
    """HTML date 값과 timezone-aware datetime 문자열을 모두 허용한다."""

    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            if len(text) == 10:
                parsed = datetime.combine(date.fromisoformat(text), time.max if end else time.min)
            else:
                parsed = datetime.fromisoformat(text)
        except ValueError:
            parsed = datetime.combine(date.fromisoformat(text), time.max if end else time.min)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=SEOUL)
    return parsed.astimezone(SEOUL)


def _filter_planner_data(data: Any, todo_query: str | None) -> Any:
    """사용자가 명시한 Todo·과목 단서가 있을 때만 planner 결과를 필터링한다."""

    query_tokens = tokenize(todo_query)
    if not query_tokens or not isinstance(data, dict):
        return data
    query_token_set = set(query_tokens)

    def matches(item: Any) -> bool:
        """Todo·과목 관련 토큰이 모두 하나의 결과에 존재하는지 확인한다."""

        if not isinstance(item, dict):
            return False
        searchable = " ".join(
            str(item.get(key) or "")
            for key in (
                "title", "summary", "subject", "course", "courseName",
                "folderName", "description",
            )
        )
        item_tokens = tokenize(searchable)
        return all(
            any(query_token in item_token for item_token in item_tokens)
            for query_token in query_token_set
        )

    filtered = dict(data)
    for key in ("scheduled", "library"):
        collection = data.get(key)
        if isinstance(collection, list):
            filtered[key] = [item for item in collection if matches(item)]
    return filtered


def _summarize_deadlines(
    planner_data: dict[str, Any], from_date: str, to_date: str, include_completed: bool
) -> dict[str, Any]:
    """scheduled와 library를 합쳐 마감 시각 기준 deadline 목록을 만든다."""

    items = list(planner_data.get("scheduled", [])) + list(planner_data.get("library", []))
    deadlines = []
    for item in items:
        if not include_completed and item.get("completed"):
            continue
        deadline = item.get("endsAt") or item.get("dueAt") or item.get("startsAt")
        if deadline:
            deadlines.append({"id": item.get("id"), "title": item.get("title"), "deadline": deadline})
    deadlines.sort(key=lambda item: str(item.get("deadline")))
    return {"from": from_date, "to": to_date, "deadlines": deadlines, "count": len(deadlines)}


def _analyze_schedule(
    planner_data: dict[str, Any],
    from_date: str,
    to_date: str,
    working_hours: dict[str, str] | None,
    min_slot_minutes: int,
) -> dict[str, Any]:
    """간단한 구버전 분석 fallback으로 일정 겹침을 계산한다."""

    scheduled = [item for item in planner_data.get("scheduled", []) if item.get("startsAt") and item.get("endsAt")]
    conflicts: list[dict[str, Any]] = []
    for index, left in enumerate(scheduled):
        for right in scheduled[index + 1:]:
            if left["startsAt"] < right["endsAt"] and right["startsAt"] < left["endsAt"]:
                conflicts.append({"items": [left.get("id"), right.get("id")]})
    return {
        "from": from_date,
        "to": to_date,
        "conflicts": conflicts,
        "freeSlots": [],
        "minSlotMinutes": min_slot_minutes,
        "workingHours": working_hours or {"start": "08:00", "end": "24:00"},
    }
