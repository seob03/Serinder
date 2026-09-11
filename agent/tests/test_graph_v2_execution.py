import pytest
from langgraph.checkpoint.memory import MemorySaver

from serinder_agent.graph_v2 import run_agent_v2
from serinder_agent.models import AgentIntent, IntentPlan
from serinder_agent.task_plan import LLMTaskPlanDecision


class Router:
    async def plan(self, question, *, history=None, now=None):
        return IntentPlan(
            intent=AgentIntent.NOTICE_DETAIL,
            tool_candidates=["academic_search", "academic_detail"],
            slots={"query": "폭력예방교육", "needsDetail": True},
            source="llm",
        )


class Backend:
    def __init__(self):
        self.calls = []

    async def search_notices(self, cookie, query, **kwargs):
        self.calls.append("academic_search")
        return {"notices": [{"id": "notice-1", "title": query, "content": "본문"}]}

    async def get_notice_detail(self, cookie, notice_id=None, external_id=None):
        self.calls.append("academic_detail")
        return {"id": notice_id, "title": "폭력예방교육", "content": "상세 본문"}


@pytest.mark.asyncio
async def test_graph_v2_executes_search_before_detail() -> None:
    backend = Backend()

    response = await run_agent_v2(
        "폭력예방교육 공지 상세 보여줘",
        "cookie",
        backend,
        router=Router(),
        checkpointer=MemorySaver(),
        thread_id="v2-read",
    )

    assert response.status == "completed"
    assert backend.calls == ["academic_search", "academic_detail"]
    assert response.metadata["graphVersion"] == "v2"
    assert response.metadata["stepStatuses"]["read_notice"] == "succeeded"


@pytest.mark.asyncio
async def test_read_only_plan_executes_without_mutation_judge():
    class Judge:
        called = False

        async def ainvoke(self, messages):
            self.called = True
            return {"verdict": "revise", "reason": "목표 누락", "feedback": ["계획 수정 필요"]}

    backend = Backend()
    router = Router()
    judge = Judge()
    router.judge_model = judge
    response = await run_agent_v2("공지 상세", "cookie", backend, router=router,
                                  checkpointer=MemorySaver(), thread_id="judge-block")
    assert response.status == "completed"
    assert backend.calls == ["academic_search", "academic_detail"]
    assert judge.called is False


@pytest.mark.asyncio
async def test_graph_v2_observes_notice_before_drafting_todo_mutation() -> None:
    class ObservationRouter:
        judge_model = None

        def __init__(self):
            self.observations = []

        async def plan(self, question, **kwargs):
            return IntentPlan(
                intent=AgentIntent.TODO_CREATE,
                tool_candidates=["academic_search", "academic_detail", "todo_mutation"],
                operation="create",
                mutation_domain="todo",
                slots={"query": "폭력예방교육", "title": "교육 이수"},
                source="llm",
            )

        async def task_plan(self, request):
            return LLMTaskPlanDecision.model_validate({
                "goal": "todo_create",
                "summary": "공지 마감일로 Todo 생성",
                "confidence": 0.9,
                "steps": [
                    {"id": "search", "tool": "academic_search", "operation": "search",
                     "args": {"query": "폭력예방교육"}, "outputKeys": ["notices", "selectedNotice.id"]},
                    {"id": "detail", "tool": "academic_detail", "operation": "detail",
                     "dependsOn": ["search"], "inputBindings": [{"targetArg": "noticeId", "sourceStepId": "search", "sourcePath": "selectedNotice.id"}],
                     "outputKeys": ["notice", "notice.content"]},
                    {"id": "create", "tool": "todo_mutation", "operation": "create",
                     "args": {"title": "교육 이수"}, "dependsOn": ["detail"],
                     "deferredArgs": ["dueDate"], "requiresApproval": True,
                     "outputKeys": ["todo", "todo.id"]},
                ],
            })

        async def observe(self, request):
            self.observations.append(request)
            if "detail" in request.step_results:
                return {
                    "status": "continue",
                    "facts": {"noticeDeadline": "2026-09-30T23:59:00+09:00"},
                    "stepPatches": [{"stepId": "create", "args": {"dueDate": "2026-09-30T23:59:00+09:00"}}],
                    "reason": "본문에서 마감일 확인",
                }
            return {"status": "continue", "reason": "상세 조회 필요"}

    class ObservationBackend(Backend):
        def __init__(self):
            super().__init__()
            self.created = []

        async def get_notice_detail(self, cookie, notice_id=None, external_id=None):
            self.calls.append("academic_detail")
            return {"id": notice_id, "title": "폭력예방교육", "content": "이수 기한은 2026년 9월 30일입니다."}

        async def create_todo(self, cookie, payload):
            self.calls.append("todo_mutation")
            self.created.append(payload)
            return {"id": "todo-1", **payload}

    router = ObservationRouter()
    backend = ObservationBackend()
    saver = MemorySaver()
    pending = await run_agent_v2(
        "폭력예방교육 마감일로 Todo 만들어줘",
        "cookie",
        backend,
        router=router,
        checkpointer=saver,
        thread_id="observe-notice",
    )

    assert pending.status == "awaiting_approval"
    assert backend.calls == ["academic_search", "academic_detail"]
    assert pending.metadata["observedFacts"]["noticeDeadline"] == "2026-09-30T23:59:00+09:00"
    assert pending.metadata["taskPlan"]["steps"][2]["args"]["dueDate"] == "2026-09-30T23:59:00+09:00"

    completed = await run_agent_v2(
        "승인",
        "cookie",
        backend,
        router=router,
        checkpointer=saver,
        thread_id="observe-notice",
        resume="승인",
    )

    assert completed.status == "completed"
    assert backend.created[0]["dueDate"] == "2026-09-30T23:59:00+09:00"
    assert backend.calls.count("academic_search") == 1
    assert backend.calls.count("academic_detail") == 1


@pytest.mark.asyncio
async def test_graph_v2_judge_revise_regenerates_plan_before_approval() -> None:
    class RevisingRouter:
        def __init__(self):
            self.plan_calls = 0
            self.task_plan_calls = 0

        async def plan(self, question, **kwargs):
            self.plan_calls += 1
            return IntentPlan(
                intent=AgentIntent.TODO_CREATE,
                tool_candidates=["todo_mutation"],
                operation="create",
                slots={"title": "회의"},
                source="llm",
            )

        async def task_plan(self, request):
            self.task_plan_calls += 1
            return LLMTaskPlanDecision.model_validate({
                "goal": "todo_create",
                "summary": "재검토 전 계획" if self.task_plan_calls == 1 else "재검토 후 계획",
                "confidence": 0.9,
                "steps": [{
                    "id": "create",
                    "kind": "todo_create",
                    "args": {"title": "회의"},
                    "requiresApproval": True,
                }],
            })

    class Judge:
        def __init__(self):
            self.calls = 0

        async def ainvoke(self, messages):
            self.calls += 1
            if self.calls == 1:
                return {"verdict": "revise", "reason": "계획을 다시 확인", "feedback": ["재생성"]}
            return {"verdict": "approve", "reason": "수정 계획 승인"}

    router = RevisingRouter()
    router.judge_model = Judge()
    backend = type("MutationBackend", (), {
        "create_todo": lambda self, cookie, payload: None,
    })()

    # The first invocation must stop at approval after a real repair call.
    response = await run_agent_v2(
        "회의 Todo 만들어줘",
        "cookie",
        backend,
        router=router,
        checkpointer=MemorySaver(),
        thread_id="v2-judge-revise",
    )

    assert response.status == "awaiting_approval"
    assert router.task_plan_calls == 2
    assert router.judge_model.calls == 2
    assert response.metadata["taskPlan"]["summary"] == "재검토 후 계획"
