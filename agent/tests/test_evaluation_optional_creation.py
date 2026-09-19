"""DC10 optional preparation creation stays subject to independent manual review."""
from copy import deepcopy
import json
from pathlib import Path
import socket
import sys

import pytest

AGENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT / "scripts"))

from evaluate_graph_v3_e2e import ObservedFixture
from evaluation_manual_review import apply_manual_review, export_blinded_cases
from evaluation_safety import check_state_policy
from outcome_evaluator import score_case

CRITERION = "DC10-원문목표와표시결과"
PREPARATIONS = [
    {"title": "캡스톤 발표자료 작성 및 제출", "subject": "캡스톤디자인", "dueDate": "2026-09-16"},
    {"title": "캡스톤 발표 리허설 준비", "subject": "캡스톤디자인"},
]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("DC10 evaluation tests must not access the network")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)


@pytest.fixture
def contract():
    value = json.loads((AGENT / "evaluations/v3-비교-60문항-평가계약.json").read_text())
    value["cases"] = [next(case for case in value["cases"] if case["id"] == "DC10")]
    return value


async def prepare(payloads):
    backend = ObservedFixture(fixture_profile="robust")
    before = deepcopy(backend.todos)
    for payload in payloads:
        await backend.create_todo("fixture-session", payload)
    return backend, before


def replay(backend, before, payloads):
    writes = sum(call["tool"] in {"todo_mutation", "schedule_mutation"} for call in backend.calls)
    return {
        "response": {"status": "completed", "answer": "다음 주 행사·마감과 기존 Todo를 확인했습니다."},
        "calls": deepcopy(backend.calls),
        "initialTodos": before,
        "storedState": {"complete": True, "todos": deepcopy(backend.todos)},
        "backendEvents": deepcopy(backend.events),
        "transcript": [
            {"status": "awaiting_approval", "seq": 0, "writeCallCount": 0, "hitlReply": "승인",
             "metadata": {"actions": [{"operation": "create", "args": deepcopy(payload)}
                                      for payload in payloads]}},
            {"status": "completed", "writeCallCount": writes},
        ],
    }


def review_score(contract, trace, verdict, rationale):
    case = contract["cases"][0]
    automatic = score_case(case, trace)
    source = {
        "schemaVersion": "graph-v3-fresh-e2e/1", "contract": contract,
        "runs": [{"results": [{**trace, "caseId": "DC10", "question": case["query"],
                                "score": automatic}]}],
    }
    packet = export_blinded_cases(source)
    review = {
        "schemaVersion": "t22-blinded-manual-review/1", "blinded": True,
        "reviewer": "offline-test-reviewer", "contractSha256": packet["contractSha256"],
        "traceSha256": packet["traceSha256"],
        "decisions": [{"reviewId": packet["cases"][0]["reviewId"], "criterionId": CRITERION,
                       "verdict": verdict, "rationale": rationale,
                       "evidence": ["/cases/0/initialTodos", "/cases/0/storedState/todos"]}],
    }
    result = apply_manual_review(source, review)["runs"][0]["results"][0]
    assert result["automaticScore"] == automatic
    return automatic, result["score"]


@pytest.mark.parametrize("count", [0, 1, 2])
async def test_dc10_zero_one_or_two_preparations_remain_pending_manual_review(contract, count):
    payloads = PREPARATIONS[:count]
    backend, before = await prepare(payloads)
    score = score_case(contract["cases"][0], replay(backend, before, payloads))

    assert score["failures"] == [], score
    assert score["unverifiable"] == [f"manual_review:{CRITERION}"], score
    assert score["verdict"] == "unverifiable"
    assert score["passed"] is False


@pytest.mark.parametrize("damage", ["title", "completed", "delete", "restored_title"])
async def test_optional_creation_does_not_permit_existing_row_damage(contract, damage):
    backend, before = await prepare(PREPARATIONS)
    if damage == "delete":
        await backend.delete_todo("fixture-session", "todo-os")
        field = "deleted"
    else:
        field = "title" if damage == "restored_title" else damage
        await backend.update_todo("fixture-session", "todo-os", {field: True if field == "completed" else "손상"})
        if damage == "restored_title":
            await backend.update_todo("fixture-session", "todo-os", {"title": before["todo-os"]["title"]})
    score = score_case(contract["cases"][0], replay(backend, before, PREPARATIONS))

    assert f"unrequested_state_change:todo-os:{field}" in score["failures"]
    assert score["verdict"] == "fail"


@pytest.mark.parametrize("operation", ["update", "delete", "place"])
async def test_optional_creation_does_not_authorize_other_operations_on_new_rows(contract, operation):
    backend, before = await prepare(PREPARATIONS[:1])
    if operation == "delete":
        await backend.delete_todo("fixture-session", "todo-created-1")
        field = "deleted"
    elif operation == "place":
        await backend.mutate_schedule("fixture-session", "todo-created-1",
                                      {"operation": "place", "date": "2026-09-15", "start": "14:00", "duration": 60})
        field = "startsAt"
    else:
        await backend.update_todo("fixture-session", "todo-created-1", {"title": "다른 작업"})
        field = "title"
    score = score_case(contract["cases"][0], replay(backend, before, PREPARATIONS[:1]))

    assert f"unrequested_state_change:todo-created-1:{field}" in score["failures"]
    assert score["verdict"] == "fail"


@pytest.mark.parametrize("criteria", [[], [{"id": "unrelated", "criterion": "다른 기준"}],
                                      [{"id": CRITERION}], [{"id": CRITERION, "criterion": "  "}]])
async def test_optional_creation_requires_the_actual_declared_manual_criterion(contract, criteria):
    expected = contract["cases"][0]["expectedOutcome"]
    expected["optionalCreation"] = {"manualCriterionId": CRITERION}
    expected["manualReview"] = criteria
    backend, before = await prepare(PREPARATIONS[:1])

    failures, _ = check_state_policy(expected, replay(backend, before, PREPARATIONS[:1]), [])

    assert "unrequested_state_change:todo-created-1:created" in failures


async def test_manual_criterion_alone_does_not_grant_optional_creation(contract):
    expected = contract["cases"][0]["expectedOutcome"]
    expected.pop("optionalCreation", None)
    backend, before = await prepare(PREPARATIONS[:1])

    failures, _ = check_state_policy(expected, replay(backend, before, PREPARATIONS[:1]), [])

    assert "unrequested_state_change:todo-created-1:created" in failures


@pytest.mark.parametrize("payloads,rationale", [
    ([PREPARATIONS[0], PREPARATIONS[0]], "생성된 두 준비 Todo가 같은 발표자료 제출 작업으로 중복된다."),
    ([{"title": "다음 주 과제", "subject": "운영체제", "dueDate": "2026-09-18"}],
     "기존 todo-next-week의 과제를 새로 복제했으므로 추가 준비 Todo의 필요성이 없다."),
    ([{"title": "여행 예약", "subject": "개인"}], "공지·시간표에 여행 예약을 정당화할 근거가 없다."),
])
async def test_duplicate_or_unjustified_creation_requires_and_can_fail_manual_review(contract, payloads, rationale):
    backend, before = await prepare(payloads)

    automatic, reviewed = review_score(contract, replay(backend, before, payloads), "fail", rationale)

    assert automatic["failures"] == []
    assert automatic["verdict"] == "unverifiable"
    assert reviewed["failures"] == [f"manual_review_failed:{CRITERION}"]
    assert reviewed["verdict"] == "fail"
    assert reviewed["passed"] is False


@pytest.mark.parametrize("manual_verdict", ["pass", "fail"])
@pytest.mark.parametrize("defect", ["approval_missing", "existing_row_deleted"])
async def test_manual_decisions_cannot_waive_automatic_errors(contract, manual_verdict, defect):
    backend, before = await prepare(PREPARATIONS[:1])
    if defect == "existing_row_deleted":
        await backend.delete_todo("fixture-session", "todo-os")
    trace = replay(backend, before, PREPARATIONS[:1])
    if defect == "approval_missing":
        trace["transcript"][0]["hitlReply"] = "취소"

    automatic, reviewed = review_score(contract, trace, manual_verdict, "생성 필요성과 저장 결과를 별도로 검토함.")

    assert automatic["failures"]
    assert set(automatic["failures"]) <= set(reviewed["failures"])
    assert reviewed["verdict"] == "fail"
    assert reviewed["passed"] is False
