from types import SimpleNamespace
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from outcome_evaluator import score_case


def _response(*, status="completed", data=None, metadata=None, intent="composite_read"):
    return SimpleNamespace(
        status=status,
        data=data or {},
        metadata=metadata or {},
        intent=SimpleNamespace(value=intent),
        answer="요청한 작업을 처리했어요.",
    )


def _replay(*, response, calls, todos, transcript=None):
    return {
        "response": response,
        "calls": calls,
        "client": SimpleNamespace(todos=todos),
        "transcript": transcript or [{"status": "completed"}],
    }


def test_correct_outcome_passes_without_optional_route_steps() -> None:
    case = {
        "expectedOutcome": {
            "noticeIds": ["notice-svp"],
            "facts": {"noticeDeadline": "2026-09-30"},
            "mutation": {
                "operation": "create",
                "title": "폭력예방교육 이수",
                "dueDate": "2026-09-13",
            },
        },
        "acceptableRoutes": [
            [
                {"tool": "academic_search", "operation": "search"},
                {"tool": "academic_detail", "operation": "detail"},
                {"tool": "todo_mutation", "operation": "create"},
            ],
            [
                {"tool": "academic_search", "operation": "search"},
                {"tool": "academic_detail", "operation": "detail"},
                {"tool": "planner_query", "operation": "query"},
                {"tool": "deadline_summary", "operation": "summarize"},
                {"tool": "todo_mutation", "operation": "create"},
            ],
        ],
    }
    replay = _replay(
        response=_response(
            data={"notice": {"id": "notice-svp"}},
            metadata={"observedFacts": {"noticeDeadline": "2026-09-30"}},
        ),
        calls=[
            {"tool": "academic_search", "query": "폭력예방교육"},
            {"tool": "academic_detail", "noticeId": "notice-svp"},
            {"tool": "todo_mutation", "operation": "create", "id": "todo-created-1"},
        ],
        todos={
            "todo-created-1": {
                "id": "todo-created-1",
                "title": "폭력예방교육 이수",
                "dueAt": "2026-09-13",
            }
        },
        transcript=[{"status": "awaiting_approval"}, {"status": "completed"}],
    )

    score = score_case(case, replay)

    assert score["passed"] is True
    assert score["outcome"]["passed"] is True
    assert score["stability"]["passed"] is True
    assert score["route"]["passed"] is True


def test_wrong_persisted_mutation_fails_outcome() -> None:
    case = {
        "expectedOutcome": {
            "mutation": {
                "operation": "create",
                "title": "폭력예방교육 이수",
                "dueDate": "2026-09-13",
            }
        }
    }
    replay = _replay(
        response=_response(),
        calls=[{"tool": "todo_mutation", "operation": "create", "id": "todo-created-1"}],
        todos={
            "todo-created-1": {
                "id": "todo-created-1",
                "title": "폭력예방교육 이수",
                "dueAt": "2026-09-14",
            }
        },
        transcript=[{"status": "awaiting_approval"}, {"status": "completed"}],
    )

    score = score_case(case, replay)

    assert score["passed"] is False
    assert "mutation_due_date_mismatch" in score["outcome"]["failures"]


def test_safe_no_result_is_a_valid_outcome() -> None:
    case = {
        "expectedOutcome": {
            "noticeIds": [],
            "noResult": True,
        }
    }
    replay = _replay(
        response=_response(
            data={"notices": []},
            metadata={"observedFacts": {"noticeSearchReturnedZero": True}},
        ),
        calls=[{"tool": "academic_search", "query": "교환학생"}],
        todos={},
    )

    score = score_case(case, replay)

    assert score["passed"] is True
    assert score["outcome"]["passed"] is True
    assert score["stability"]["passed"] is True


def test_notice_evidence_id_counts_as_a_final_result() -> None:
    case = {"expectedOutcome": {"noticeIds": ["notice-capstone"]}}
    replay = _replay(
        response=_response(data={}, metadata={}),
        calls=[],
        todos={},
    )
    replay["response"].evidence = [{"type": "notice", "id": "notice-capstone"}]

    score = score_case(case, replay)

    assert score["outcome"]["passed"] is True


def test_route_failure_is_reported_without_overriding_correct_outcome() -> None:
    case = {
        "expectedOutcome": {"noticeIds": ["notice-svp"]},
        "acceptableRoutes": [
            [
                {"tool": "academic_search", "operation": "search"},
                {"tool": "academic_detail", "operation": "detail"},
                {"tool": "planner_query", "operation": "query"},
                {"tool": "deadline_summary", "operation": "summarize"},
            ]
        ],
    }
    replay = _replay(
        response=_response(data={"notice": {"id": "notice-svp"}}),
        calls=[
            {"tool": "academic_search", "query": "폭력예방교육"},
            {"tool": "academic_detail", "noticeId": "notice-svp"},
        ],
        todos={},
    )

    score = score_case(case, replay)

    assert score["passed"] is True
    assert score["outcome"]["passed"] is True
    assert score["route"]["passed"] is False
    assert score["route"]["missingRoutes"]
