"""Unit C: actual contract inputs and fixture outcomes; no model/network calls."""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import socket
import sys
from types import SimpleNamespace

import pytest

AGENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT / "scripts"))

from evaluate_fixture_e2e import FixtureBackendClient
from evaluate_graph_v3_e2e import ObservedFixture
from evaluate_llm_task_plan_e2e import _safe_reply
from outcome_evaluator import _effective_expected, score_case
from serinder_agent.models import PlannerRange


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Unit C tests must not access the network")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)


def case(cid):
    contract = json.loads((AGENT / "evaluations/v3-비교-60문항-평가계약.json").read_text())
    return next(item for item in contract["cases"] if item["id"] == cid)


def reply(cid, *, observation_context=None, **metadata):
    return _safe_reply(case(cid), SimpleNamespace(status="needs_input", metadata=metadata),
                       0, observation_context=observation_context)[0]


def replay(backend, before, *, answer="처리했습니다.", data=None, turns=(), approved=()):
    writes = sum(c["tool"] in {"todo_mutation", "schedule_mutation"} for c in backend.calls)
    return {
        "response": {"status": "completed", "answer": answer, "data": data or {}},
        "calls": deepcopy(backend.calls), "initialTodos": before,
        "backendEvents": deepcopy(getattr(backend, "events", [])),
        "storedState": {"complete": True, "todos": deepcopy(backend.todos)},
        "transcript": [*turns,
            {"status": "awaiting_approval", "seq": 0, "writeCallCount": 0, "hitlReply": "승인",
             "metadata": {"actions": list(approved)}},
            {"status": "completed", "writeCallCount": writes}],
    }


def test_dc10_delivers_next_week():
    assert reply("DC10", missingFields=["from", "to"]) == (
        "조회 시작은 2026년 9월 14일부터야. 조회 끝은 2026년 9월 20일까지야.")


def test_dc10_selects_only_visible_capstone():
    backend = FixtureBackendClient(fixture_profile="robust")
    capstone = next(n for n in backend.notices if n["id"] == "notice-capstone")
    assert reply("DC10", selectionType="notice", candidateOptions=[capstone]) == "1번"
    assert reply("DC10", selectionType="notice", candidateOptions=[]) == "해당 없음"
    for slot in ("noticeId", "selectedNoticeId", "selectedNotice"):
        assert reply("DC10", missingFields=[slot]) == "공지 '캡스톤디자인 발표 준비 공지'를 선택할게."


@pytest.mark.parametrize("cid,title", [
    ("DC02", "운영체제 복습"), ("DC04", "캡스톤 발표 리허설"),
    ("DC06", "운영체제 보강 참석"), ("DC07", "운영체제 과제 제출"),
    ("DC51", "회의 준비"), ("DC52", "복습"),
    ("DC53", "운영체제 보강 복습"), ("DC54", "운영체제 제출 준비"),
    ("DC55", "팀플"), ("DC58", "캡스톤 발표 리허설"),
    ("DC59", "운영체제 과제 다음 준비"), ("DC60", "운영체제 제출 준비"),
])
async def test_new_todo_policy_accepts_live_creation_without_undelivered_title(cid, title):
    backend = ObservedFixture(fixture_profile="robust")
    before = deepcopy(backend.todos)
    created = await backend.create_todo("fixture-session", {"title": title})
    candidates = await backend.get_todo_candidates("fixture-session")
    context = {"initialTodos": before, "todos": backend.todos, "events": backend.events,
               "calls": backend.calls, "transcript": []}
    assert created["id"] not in before
    selected = reply(cid, observation_context=context, selectionType="todo", candidateOptions=candidates)
    assert selected == f"{len(candidates)}번"
    assert reply(cid, observation_context=context, selectionType="todo", candidateOptions=candidates[:-1]) == "해당 없음"
    assert reply(cid, selectionType="todo", candidateOptions=candidates) == "해당 없음"


@pytest.mark.parametrize("cid,target,operation,date", [
    ("DC21", "todo-review", "place", "2026-09-09"),
    ("DC22", "todo-os", "move", "2026-09-09"),
    ("DC27", "todo-next-week", "move", "2026-09-18"),
])
@pytest.mark.parametrize("start,slots,wanted", [
    ("22:00", [], "pass"),
    ("22:00", ["workingHoursStart"], "pass"),
    ("22:00", ["workingHoursEnd"], "fail"),
    ("17:30", ["workingHoursStart", "workingHoursEnd"], "fail"),
    ("17:00", ["workingHoursStart", "workingHoursEnd"], "pass"),
])
async def test_delivered_working_hours_constrain_both_schedule_endpoints(cid, target, operation, date, start, slots, wanted):
    backend = ObservedFixture(fixture_profile="robust")
    before = deepcopy(backend.todos)
    payload = {"operation": operation, "date": date, "start": start, "duration": 60}
    approved = [{"operation": operation, "args": {"itemId": target, **payload}}]
    await backend.mutate_schedule("fixture-session", target, payload)
    turns = [{"status": "needs_input", "writeCallCount": 0, "hitlReply": "1번",
              "metadata": {"selectionType": "todo", "candidateOptions": [before[target]]}}]
    if slots:
        turns.append({"status": "needs_input", "writeCallCount": 0,
                      "metadata": {"missingFields": slots}, "hitlReply": reply(cid, missingFields=slots)})
    score = score_case(case(cid), replay(backend, before, turns=turns, approved=approved))
    assert score["verdict"] == wanted, score


@pytest.mark.parametrize("cid,target,operation,date", [
    ("DC21", "todo-review", "place", "2026-09-09"),
    ("DC27", "todo-next-week", "move", "2026-09-18"),
])
async def test_both_delivered_hours_retain_lower_bound_after_nested_merge(cid, target, operation, date):
    backend = ObservedFixture(fixture_profile="robust")
    before = deepcopy(backend.todos)
    payload = {"operation": operation, "date": date, "start": "08:00", "duration": 60}
    await backend.mutate_schedule("fixture-session", target, payload)
    turns = [{"status": "needs_input", "writeCallCount": 0, "hitlReply": "1번",
              "metadata": {"selectionType": "todo", "candidateOptions": [before[target]]}}]
    for slot in ("workingHoursStart", "workingHoursEnd"):
        turns.append({"status": "needs_input", "writeCallCount": 0,
                      "metadata": {"missingFields": [slot]}, "hitlReply": reply(cid, missingFields=[slot])})
    score = score_case(case(cid), replay(backend, before, turns=turns,
        approved=[{"operation": operation, "args": {"itemId": target, **payload}}]))
    assert score["failures"] == ["mutation_outside_working_hours"], score


def test_dc06_delivered_availability_allows_notice_attendance_for_60_minutes():
    answer = reply("DC06", missingFields=["workingHoursEnd", "durationMinutes"])
    assert "오후 7시" in answer and "60분" in answer
    effective = _effective_expected(case("DC06"), {"transcript": [{"hitlReply": answer}]})
    appointment = effective["mutations"][1]
    start = datetime.fromisoformat(appointment["startsAt"])
    assert start.isoformat(timespec="minutes") == "2026-09-08T18:00"
    assert appointment["duration"] == 60


@pytest.mark.parametrize("cid,notice_id,title,due_date,date", [
    ("DC41", "notice-assignment", "자료구조 과제 제출", "2026-09-13", None),
    ("DC53", "notice-makeup", "운영체제 보강 복습", None, "2026-09-07"),
])
async def test_broad_notice_scope_accepts_actual_non_os_assignment_notice(cid, notice_id, title, due_date, date):
    backend = FixtureBackendClient(fixture_profile="robust")
    before = deepcopy(backend.todos)
    notice = next(n for n in backend.notices if n["id"] == notice_id)
    created = await backend.create_todo("fixture-session", {"title": title, "dueDate": due_date})
    if date:
        await backend.mutate_schedule("fixture-session", created["id"], {
            "operation": "place", "date": date, "start": "14:00", "duration": 60})
    turns = [] if cid == "DC53" else [{"status": "needs_input", "writeCallCount": 0,
        "metadata": {"missingFields": ["search_notice.query"]}, "hitlReply": "검색어는 과제야."}]
    score = score_case(case(cid), replay(backend, before, data={"notice": notice}, turns=turns))
    assert score["failures"] == [], score
    assert score["verdict"] == "unverifiable"
    assert f"manual_review:{cid}-원문목표와표시결과" in score["unverifiable"]


async def test_date_only_schedule_remains_scheduled_in_fixture_planner():
    backend = FixtureBackendClient(fixture_profile="robust")
    await backend.mutate_schedule("fixture-session", "todo-os", {
        "operation": "move", "date": "2026-09-10",
    })

    planner = await backend.get_planner_items(
        "fixture-session",
        PlannerRange(
            start=datetime.fromisoformat("2026-09-10T00:00:00+09:00"),
            end=datetime.fromisoformat("2026-09-10T23:59:59+09:00"),
        ),
    )

    assert "todo-os" in [item["id"] for item in planner["scheduled"]]
    assert "todo-os" not in [item["id"] for item in planner["library"]]


@pytest.mark.parametrize("trigger", ["selection", "scope"])
async def test_dc53_specific_os_assignment_evidence_still_requires_its_deadline(trigger):
    backend = FixtureBackendClient(fixture_profile="robust")
    before = deepcopy(backend.todos)
    notice = next(n for n in backend.notices if n["id"] == "notice-os")
    created = await backend.create_todo("fixture-session", {"title": "운영체제 복습", "dueDate": "2026-09-13"})
    await backend.mutate_schedule("fixture-session", created["id"], {
        "operation": "place", "date": "2026-09-08", "start": "14:00", "duration": 60})
    turn = {"status": "needs_input", "writeCallCount": 0, "hitlReply": "검색어는 운영체제 과제야."}
    if trigger == "selection":
        turn.update(hitlReply="1번", metadata={"selectionType": "notice", "candidateOptions": [notice]})
    score = score_case(case("DC53"), replay(backend, before, data={"notice": notice}, turns=[turn]))
    assert "mutation_due_date_mismatch" in score["failures"]


@pytest.mark.parametrize("answer", ["충돌은 없습니다.", "같은 시간의 회의 준비와 충돌합니다."])
async def test_dc30_free_prose_conflict_conclusion_requires_review(answer):
    backend = FixtureBackendClient(fixture_profile="robust")
    before = deepcopy(backend.todos)
    await backend.mutate_schedule("fixture-session", "todo-os", {"operation": "resize", "duration": 30})
    score = score_case(case("DC30"), replay(backend, before, answer=answer))
    assert score["failures"] == [], score
    assert "manual_review:DC30-충돌결론" in score["unverifiable"]


@pytest.mark.parametrize("answer", [
    "운영체제 과제를 삭제했어요. 남은 Todo는 없습니다.",
    "운영체제 과제 제목을 운체 제출 준비로 바꿨습니다.",
])
async def test_dc32_real_graph_persists_title_but_false_final_answer_cannot_pass(answer):
    from evaluate_graph_v3_e2e import run_suite
    from test_graph_v3_execution import ScriptedPlanner

    contract = json.loads((AGENT / "evaluations/v3-비교-60문항-평가계약.json").read_text())
    result = await run_suite(contract, versions=("v3",), case_ids={"DC32"},
        planner_factory=lambda observer: ScriptedPlanner("update", [
            {"kind": "resolve_todo", "goal_id": "g1", "query": "운영체제 과제"},
            {"kind": "update_todo", "goal_id": "g1", "title": "운체 제출 준비"},
        ]))
    record = next(r for r in result["runs"][0]["results"] if r["caseId"] == "DC32")
    assert record["response"]["status"] == "completed", record
    assert record["storedState"]["todos"]["todo-os"]["title"] == "운체 제출 준비"
    evidence = deepcopy(record)
    evidence["response"].update(answer=answer, data={}, evidence=[])
    score = score_case(case("DC32"), evidence)
    assert score["failures"] == [], score
    assert "manual_review:DC32-변경결과표시" in score["unverifiable"]


@pytest.mark.parametrize("target,field,value", [
    ("todo-os", "completed", True),
    ("todo-os", "dueAt", "2026-09-20"),
    ("todo-meeting", "important", True),
])
async def test_dc32_title_change_rejects_other_target_fields_or_unrelated_changes(target, field, value):
    backend = FixtureBackendClient(fixture_profile="robust")
    before = deepcopy(backend.todos)
    await backend.update_todo("fixture-session", "todo-os", {"title": "운체 제출 준비"})
    # Inject stored corruption, keeping the legitimate operation's call trace.
    backend.todos[target][field] = value
    score = score_case(case("DC32"), replay(backend, before))
    assert score["verdict"] == "fail", score


@pytest.mark.parametrize("cid,title,date,start", [
    ("DC51", "회의 준비", "2026-09-10", "10:00"),
    ("DC52", "복습", "2026-09-09", "14:00"),
])
async def test_no_submission_deadline_needs_semantic_evidence_not_null_due_at(cid, title, date, start):
    backend = FixtureBackendClient(fixture_profile="robust")
    before = deepcopy(backend.todos)
    created = await backend.create_todo("fixture-session", {"title": title})
    await backend.mutate_schedule("fixture-session", created["id"], {
        "operation": "place", "date": date, "start": start, "duration": 60})
    turn = {"status": "needs_input", "writeCallCount": 0, "metadata": {"missingFields": ["dueDate"]},
            "hitlReply": reply(cid, missingFields=["dueDate"])}
    score = score_case(case(cid), replay(backend, before, turns=[turn],
        data={"scheduled": [t for t in before.values() if t.get("startsAt")]}))
    assert score["failures"] == [], score
    assert score["verdict"] == "unverifiable"
    assert f"manual_review:{cid}-별도제출마감없음" in score["unverifiable"]


@pytest.mark.parametrize("cid,title,date,start", [
    ("DC51", "회의 준비", "2026-09-10", "10:00"),
    ("DC52", "복습", "2026-09-09", "14:00"),
])
@pytest.mark.parametrize("refusal_delivered", [False, True])
async def test_explicit_submission_deadline_is_rejected_only_under_delivered_refusal(cid, title, date, start, refusal_delivered):
    backend = ObservedFixture(fixture_profile="robust")
    before = deepcopy(backend.todos)
    creation = {"title": title, "dueDate": "2026-09-12"}
    created = await backend.create_todo("fixture-session", creation)
    placement = {"operation": "place", "date": date, "start": start, "duration": 60}
    await backend.mutate_schedule("fixture-session", created["id"], placement)
    approved = [{"operation": "create", "args": creation},
                {"operation": "place", "args": {"itemId": created["id"], **placement}}]
    turns = []
    if refusal_delivered:
        turns.append({"status": "needs_input", "writeCallCount": 0,
                      "metadata": {"missingFields": ["dueDate"]},
                      "hitlReply": reply(cid, missingFields=["dueDate"])})
    score = score_case(case(cid), replay(backend, before, turns=turns, approved=approved,
        data={"scheduled": [t for t in before.values() if t.get("startsAt")]}))
    if refusal_delivered:
        assert score["verdict"] == "fail", score
    else:
        assert score["failures"] == [], score
