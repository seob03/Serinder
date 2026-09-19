"""U8 runner contracts; real graphs/fixture/scorer, deterministic model boundaries."""
from copy import deepcopy
from contextlib import contextmanager, nullcontext
import importlib
import json
from pathlib import Path
import socket
import sys

import pytest

AGENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT / "scripts"))


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("runner tests must never access the network")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)


def runner():
    path = AGENT / "scripts/evaluate_graph_v3_e2e.py"
    assert path.exists(), "U8 fresh fixture runner is not implemented"
    return importlib.import_module("evaluate_graph_v3_e2e")


def creation_case(case_id="C1"):
    return {
        "id": case_id, "query": "검증 과제 Todo 만들어줘",
        "hitlReplies": {"approval": "승인", "fields": ["검증 과제"]},
        "expectedOutcome": {"status": "completed", "mutation": {
            "operation": "create", "title": "검증 과제",
        }},
    }


def contract(*cases):
    from evaluate_fixture_e2e import FixtureBackendClient
    fixture = FixtureBackendClient(fixture_profile="robust")
    return {
        "schemaVersion": "v3-evaluation-contract/1", "cases": list(cases),
        "referenceNow": "2026-09-07T09:00:00+09:00", "timezone": "Asia/Seoul",
        "judge": "off", "fixtureProfile": "robust", "officialComparisonReady": False,
        "fixtureSnapshot": {"notices": fixture.notices, "todos": fixture.todos},
    }


class CreateRouter:
    source = "llm"
    planner_mode = "llm"
    judge_model = None

    async def plan(self, question, **kwargs):
        from serinder_agent.models import IntentPlan
        return IntentPlan(intent="todo_create", toolCandidates=["todo_mutation"],
                          operation="create", slots={"title": "검증 과제"}, source="llm")

    async def task_plan(self, request):
        from serinder_agent.task_plan import LLMTaskPlanDecision
        return LLMTaskPlanDecision(goal="todo_create", summary="Todo 생성", confidence=1,
                                  steps=[{"id": "create", "kind": "todo_create",
                                          "args": {"title": "검증 과제"}, "requiresApproval": True}])


class CreatePlanner:
    async def goals(self, question, **kwargs):
        from serinder_agent.v3.models import GoalPlan
        return GoalPlan(goals=[{"id": "g1", "kind": "create", "description": question}])

    async def next_action(self, context):
        return {"kind": "create_todo", "goal_id": "g1", "title": "검증 과제"}


@pytest.mark.asyncio
async def test_each_selected_case_is_grouped_and_scored_in_phoenix(monkeypatch):
    r = runner()
    seen = []
    span = object()

    class Provider:
        def force_flush(self):
            seen.append(("flushed",))
            return True

    provider = Provider()

    def case_span(actual_provider, **identity):
        seen.append(("started", actual_provider, identity))
        return nullcontext(span)

    def record_result(actual_span, record):
        seen.append(("recorded", actual_span, record["caseId"]))

    async def fake_run_case(case, version, frozen, factory, config):
        return {
            "caseId": case["id"],
            "version": version,
            "runnerError": None,
            "actorCalls": [],
            "score": {"passed": False, "verdict": "fail"},
            "cost": {"modelCalls": 0},
        }

    @contextmanager
    def tracing():
        try:
            yield provider
        finally:
            provider.force_flush()

    monkeypatch.setattr(r, "phoenix_tracing", tracing)
    monkeypatch.setattr(r, "evaluation_case_span", case_span)
    monkeypatch.setattr(r, "record_evaluation_result", record_result)
    monkeypatch.setattr(r, "_run_case", fake_run_case)
    monkeypatch.setattr(r, "code_snapshot", lambda: {"frozen": True})

    await r.run_suite(
        contract(creation_case("C1"), creation_case("C2"), creation_case("C3")),
        versions=("v3",),
        case_ids={"C1", "C2"},
        planner_factory=lambda observer: CreatePlanner(),
    )

    assert seen == [
        ("started", provider, {
            "case_id": "C1", "version": "v3", "repeat": 1, "category": None,
        }),
        ("recorded", span, "C1"),
        ("started", provider, {
            "case_id": "C2", "version": "v3", "repeat": 1, "category": None,
        }),
        ("recorded", span, "C2"),
        ("flushed",),
    ]


@pytest.mark.asyncio
async def test_fresh_versions_isolate_state_and_accept_frontend_approval():
    r = runner()
    result = await r.run_suite(contract(creation_case(), creation_case("C2")),
                               router_factory=lambda observer: CreateRouter(),
                               planner_factory=lambda observer: CreatePlanner(),
                               config=r.RunConfig(max_turns=2))
    records = [record for run in result["runs"] for record in run["results"]]
    assert len(records) == 4
    assert len({record["threadId"] for record in records}) == 4
    for record in records:
        assert "todo-created-1" not in record["initialTodos"]
        if record["version"] == "v2":
            assert record["transcript"][0]["resume"] == {"approved": True}
        assert record["response"]["status"] == "completed"
        assert record["storedState"]["todos"]["todo-created-1"]["title"] == "검증 과제"
        assert "todo-created-2" not in record["storedState"]["todos"]
        assert record["milestones"]["graphEntered"] is True
        assert record["milestones"]["firstWrite"] is not None
        assert record["checkpoints"]
        methods = [event["method"] for event in record["actorCalls"]]
        assert ("goals" in methods) == (record["version"] == "v3")
        assert ("task_plan" in methods) == (record["version"] == "v2")
    assert result["protocol"]["officialComparisonReady"] is False
    assert result["protocol"]["baseline"] == "current-code-v2"


@pytest.mark.asyncio
async def test_approval_payload_call_and_readback_are_recorded_in_order():
    r = runner()
    result = await r.run_suite(contract(creation_case()), versions=("v3",),
                               planner_factory=lambda observer: CreatePlanner())
    record = result["runs"][0]["results"][0]
    approval = next(t for t in record["transcript"] if t["status"] == "awaiting_approval")
    assert approval["writeCallCount"] == 0
    assert approval["resume"] == {"interruptId": approval["metadata"]["interruptId"], "approved": True}
    assert approval["metadata"]["pendingAction"]["args"]["title"] == "검증 과제"
    write = next(e for e in record["backendEvents"] if e["method"] == "create_todo")
    assert write["input"]["payload"]["title"] == "검증 과제"
    assert "todo-created-1" not in write["before"]
    assert write["after"]["todo-created-1"]["title"] == "검증 과제"
    assert any(e["method"] == "get_todo_candidates" and e["seq"] > write["seq"]
               for e in record["backendEvents"])
    assert record["transcript"][-1]["writeCallCount"] == 1
    assert "write_verified" in {e["type"] for e in record["response"]["metadata"]["events"]}


@pytest.mark.asyncio
async def test_generation_failure_and_unselected_cases_keep_manifest_denominator():
    r = runner()
    class BrokenPlanner(CreatePlanner):
        async def goals(self, question, **kwargs):
            raise ValueError("bad generation")
    original = json.loads(r.DEFAULT_MANIFEST.read_text())
    result = await r.run_suite(original, versions=("v3",), case_ids={"DC01"},
                               planner_factory=lambda observer: BrokenPlanner())
    run = result["runs"][0]
    assert run["summary"]["total"] == 60
    assert run["summary"]["passed"] == 0
    assert run["summary"]["missing"] == 59
    record = run["results"][0]
    assert record["milestones"]["graphEntered"] is True
    assert record["milestones"]["generationFailed"] is True
    assert record["milestones"]["firstToolCall"] is None
    assert record["milestones"]["firstWrite"] is None
    assert record["score"]["passed"] is False


@pytest.mark.asyncio
async def test_timeout_retains_evidence_and_cannot_pass():
    import asyncio
    r = runner()
    class SlowPlanner(CreatePlanner):
        async def next_action(self, context):
            await asyncio.Event().wait()
    result = await r.run_suite(contract(creation_case()), versions=("v3",),
                               planner_factory=lambda observer: SlowPlanner(),
                               config=r.RunConfig(timeout_seconds=0.05))
    record = result["runs"][0]["results"][0]
    assert record["runnerError"] == "case_timeout"
    assert record["score"]["passed"] is False
    assert record["storedState"]["todos"] == record["initialTodos"]
    assert record["actorCalls"][0]["output"]["goals"]


def test_hitl_preserves_semantic_target_and_never_injects_hidden_id():
    from serinder_agent.models import AgentResponse
    r = runner()
    case = {"id": "S", "hitlReplies": {"selectionTargets": {"todo": "b"}}}
    snapshot = {"todos": {"a": {"id": "a", "title": "첫 과제"},
                           "b": {"id": "b", "title": "둘째 과제"}}}
    def response(version, candidates):
        meta = {"selectionType": "todo"}
        meta.update({"interruptId": "i", "pendingKind": "selection", "candidates": candidates}
                    if version == "v3" else {"candidateOptions": candidates})
        return AgentResponse(intent="composite_read", status="needs_input", answer="선택", metadata=meta)
    v2 = response("v2", [{"id": "b", "title": "둘째 과제"}, {"id": "a", "title": "첫 과제"}])
    v3 = response("v3", [{"choice": 1, "title": "첫 과제"}, {"choice": 2, "title": "둘째 과제"}])
    reply2, resume2, _ = r.hitl_reply(case, v2, "v2", 0, snapshot)
    reply3, resume3, _ = r.hitl_reply(case, v3, "v3", 0, snapshot)
    assert (reply2, resume2) == ("1번", {"selection": "1번"})
    assert (reply3, resume3) == ("2번", {"interruptId": "i", "selection": 2})
    absent = response("v3", [{"choice": 1, "title": "첫 과제"}])
    with pytest.raises(r.HITLPolicyUnsupported, match="no_match"):
        r.hitl_reply(case, absent, "v3", 0, snapshot)


def test_v3_hitl_reports_ambiguous_public_target_instead_of_answering_no_match():
    from serinder_agent.models import AgentResponse
    r = runner()
    case = {"id": "S", "hitlReplies": {"selectionTargets": {"todo": "b"}}}
    snapshot = {"todos": {
        "a": {"id": "a", "title": "과제", "subject": "운영체제", "inLibrary": True},
        "b": {"id": "b", "title": "과제", "subject": "운영체제", "inLibrary": True},
    }}
    response = AgentResponse(intent="composite_read", status="needs_input", answer="선택", metadata={
        "interruptId": "i", "pendingKind": "selection", "selectionType": "todo",
        "candidates": [
            {"choice": 1, "title": "과제", "courseName": "운영체제", "inLibrary": True, "location": "보관함"},
            {"choice": 2, "title": "과제", "courseName": "운영체제", "inLibrary": True, "location": "보관함"},
        ],
    })

    with pytest.raises(r.HITLPolicyUnsupported, match="ambiguous_match"):
        r.hitl_reply(case, response, "v3", 0, snapshot)


def test_v3_hitl_reports_ambiguous_selection_criteria_instead_of_answering_no_match():
    from serinder_agent.models import AgentResponse
    r = runner()
    case = {"id": "S", "hitlReplies": {"selectionCriteria": {"todo": {"title": "과제"}}}}
    response = AgentResponse(intent="composite_read", status="needs_input", answer="선택", metadata={
        "interruptId": "i", "pendingKind": "selection", "selectionType": "todo",
        "candidates": [
            {"choice": 1, "title": "과제", "courseName": "운영체제"},
            {"choice": 2, "title": "과제", "courseName": "자료구조"},
        ],
    })

    with pytest.raises(r.HITLPolicyUnsupported, match="ambiguous_match"):
        r.hitl_reply(case, response, "v3", 0, {"todos": {}})


def test_v3_hitl_reports_no_created_match_without_guessing_from_visible_candidates():
    from serinder_agent.models import AgentResponse
    r = runner()
    case = {"id": "S", "hitlReplies": {"selectionCriteria": {"todo": {"createdInRun": True}}}}
    response = AgentResponse(intent="composite_read", status="needs_input", answer="선택", metadata={
        "interruptId": "i", "pendingKind": "selection", "selectionType": "todo",
        "candidates": [
            {"choice": 1, "title": "기존 과제", "courseName": "운영체제"},
            {"choice": 2, "title": "기존 과제", "courseName": "자료구조"},
        ],
    })

    context = {
        "initialTodos": {"a": {"id": "a", "title": "기존 과제"}},
        "todos": {"a": {"id": "a", "title": "기존 과제"}},
        "events": [],
        "calls": [],
        "transcript": [],
    }
    with pytest.raises(r.HITLPolicyUnsupported, match="no_match"):
        r.hitl_reply(case, response, "v3", 0, {"todos": context["todos"], **context})


def test_resume_tags_fields_text_and_rejects_unbound_interrupt():
    from serinder_agent.models import AgentResponse
    r = runner()
    response = AgentResponse(intent="composite_read", status="needs_input", answer="제목", metadata={
        "pendingKind": "fields", "interruptId": "f", "missingFields": ["title"],
    })
    assert r.make_resume(response, {"title": "과제"}, "v3") == {"interruptId": "f", "fields": {"title": "과제"}}
    assert r.make_resume(response, "과제", "v3") == {"interruptId": "f", "text": "과제"}
    response.metadata.pop("interruptId")
    with pytest.raises(ValueError, match="interruptId"):
        r.make_resume(response, "과제", "v3")


@pytest.mark.parametrize("version,metadata,status,reply,expected", [
    ("v2", {}, "awaiting_approval", "승인", {"approved": True}),
    ("v2", {}, "awaiting_approval", "거부", "거부"),
    ("v2", {}, "awaiting_approval", "아니요", {"approved": False}),
    ("v2", {"selectionType": "todo"}, "needs_input", "2번", {"selection": "2번"}),
    ("v2", {"selectionType": "notice"}, "needs_input", "2번", {"message": "2번"}),
    ("v2", {"missingFields": ["title"]}, "needs_input", "과제", "과제"),
    ("v2", {"missingFields": ["from", "to"]}, "needs_input", "이번 주", {"message": "이번 주"}),
    ("v3", {"pendingKind": "fields"}, "needs_input", "취소", {"cancel": True}),
    ("v3", {"pendingKind": "fields"}, "needs_input", "요청 변경: 삭제해줘", {"intentChange": "삭제해줘"}),
    ("v3", {"pendingKind": "approval"}, "awaiting_approval", "네", {"approved": True}),
    ("v3", {"pendingKind": "approval"}, "awaiting_approval", "거부", {"text": "거부"}),
])
def test_resume_matches_frontend_build_resume(version, metadata, status, reply, expected):
    from serinder_agent.models import AgentResponse
    if version == "v3":
        metadata = {**metadata, "interruptId": "i"}
        expected = {"interruptId": "i", **expected}
    response = AgentResponse(intent="composite_read", status=status, answer="확인", metadata=metadata)
    assert runner().make_resume(response, reply, version) == expected


@pytest.mark.asyncio
async def test_dc32_real_graph_selects_subject_course_alias_without_hidden_id_reply():
    from test_graph_v3_execution import ScriptedPlanner
    r = runner()
    frozen = json.loads(r.DEFAULT_MANIFEST.read_text())
    case = next(case for case in frozen["cases"] if case["id"] == "DC32")
    planner = ScriptedPlanner("update", [
        {"kind": "resolve_todo", "goal_id": "g1", "query": "운영체제"},
        {"kind": "update_todo", "goal_id": "g1", "title": "운체 제출 준비"},
    ])
    with r.offline_network_guard():
        record = await r._run_case(case, "v3", frozen, lambda observer: planner, r.RunConfig())
    assert record["transcript"][0]["hitlReply"] == "1번"
    assert record["selectionDiagnostics"] == [{
        "turn": 0, "selectionType": "todo", "outcome": "unique_match", "choice": 1,
    }]
    assert record["storedState"]["todos"]["todo-os"]["title"] == "운체 제출 준비"
    assert "todo-os" not in json.dumps(record["transcript"][0]["resume"])
    assert "courseName" not in frozen["fixtureSnapshot"]["todos"]["todo-os"]


@pytest.mark.asyncio
async def test_v3_selection_no_match_is_a_measured_failure_not_policy_unverifiable():
    from test_graph_v3_execution import ScriptedPlanner
    r = runner()
    frozen = json.loads(r.DEFAULT_MANIFEST.read_text())
    case = deepcopy(next(case for case in frozen["cases"] if case["id"] == "DC32"))
    case["hitlReplies"]["selectionTargets"]["todo"] = "missing-todo"
    planner = ScriptedPlanner("update", [
        {"kind": "resolve_todo", "goal_id": "g1", "query": "운영체제"},
        {"kind": "update_todo", "goal_id": "g1", "title": "운체 제출 준비"},
    ])

    with r.offline_network_guard():
        record = await r._run_case(case, "v3", frozen, lambda observer: planner, r.RunConfig())

    assert record["runnerError"] == "hitl_selection_no_match"
    assert record["selectionDiagnostics"] == [{
        "turn": 0, "selectionType": "todo", "outcome": "no_match",
    }]
    assert record["score"]["verdict"] == "fail"
    assert record["score"]["passed"] is False
    assert "hitl_selection_no_match" in record["score"]["failures"]


@pytest.mark.parametrize("reason", ["no_match", "ambiguous_match"])
def test_selection_matching_failures_never_become_unverifiable(reason):
    r = runner()
    score = r._score(creation_case(), {"runnerError": f"hitl_selection_{reason}"})

    assert score["verdict"] == "fail"
    assert score["passed"] is False
    assert score["unverifiable"] != ["hitl_policy_unsupported"]


@pytest.mark.asyncio
@pytest.mark.parametrize("case_id", ["DC03", "DC08", "DC16", "DC17", "DC19"])
async def test_real_period_interrupt_delivers_both_case_answers_as_text(case_id):
    from test_graph_v3_execution import ScriptedPlanner, ref_of
    r = runner()
    frozen = json.loads(r.DEFAULT_MANIFEST.read_text())
    case = next(case for case in frozen["cases"] if case["id"] == case_id)
    class PeriodPlanner(ScriptedPlanner):
        async def interpret(self, reply, pending, context):
            return {"mode": "fields", "fields": {"period": {"kind": "week", "weekOffset": 0}}}
    planner = PeriodPlanner("read", [
        {"kind": "list_planner", "goal_id": "g1"},
        lambda c: {"kind": "answer", "goal_id": "g1", "evidence": [{"ref": ref_of(c, "planner")}]},
    ])
    with r.offline_network_guard():
        record = await r._run_case(case, "v3", frozen, lambda observer: planner, r.RunConfig())
    first = record["transcript"][0]
    assert first["metadata"]["missingFields"] == ["period"]
    assert record["runnerError"] is None
    for field in ("from", "to"):
        assert case["hitlReplies"]["fieldReplies"][field] in first["hitlReply"]
    assert first["resume"]["text"] == first["hitlReply"]
    assert record["response"]["status"] == "completed"


@pytest.mark.asyncio
@pytest.mark.parametrize("case_id,title", [
    ("DC02", "운영체제 복습"), ("DC04", "캡스톤 발표 리허설"),
    ("DC06", "운영체제 보강 참석"), ("DC07", "운영체제 과제 제출"),
    ("DC51", "회의 준비"), ("DC52", "복습"),
])
async def test_real_created_todo_binding_skips_redundant_selection_and_keeps_requested_title(case_id, title):
    from test_graph_v3_execution import ScriptedPlanner
    from serinder_agent.v3.models import GoalPlan
    r = runner()
    frozen = json.loads(r.DEFAULT_MANIFEST.read_text())
    case = deepcopy(next(case for case in frozen["cases"] if case["id"] == case_id))
    # The contract owner integrates this agreed schema; do not rewrite manifest.
    case["hitlReplies"]["selectionCriteria"]["todo"] = {"createdInRun": True}
    class Planner(ScriptedPlanner):
        async def goals(self, question, **kwargs):
            return GoalPlan(goals=[
                {"id": "g1", "kind": "create", "description": "생성"},
                {"id": "g2", "kind": "place", "description": "배치", "depends_on": ["g1"]},
            ])
    planner = Planner("create", [
        {"kind": "create_todo", "goal_id": "g1", "title": title},
        {"kind": "list_planner", "goal_id": "g2", "period": {"kind": "week", "weekOffset": 0}},
        lambda c: {"kind": "select", "goal_id": "g2", "rule": "user", "candidates": [
            {"ref": ref} for ref in {fact["value"]["id"]: ref for ref, fact in c["facts"].items()
                                     if fact["kind"] == "todo"}.values()]},
        {"kind": "place_schedule", "goal_id": "g2", "start": "2026-09-10T10:00:00+09:00", "duration": 60},
    ])
    with r.offline_network_guard():
        record = await r._run_case(case, "v3", frozen, lambda observer: planner, r.RunConfig())
    assert not [t for t in record["transcript"] if t["metadata"].get("pendingKind") == "selection"]
    events = [event for checkpoint in record["checkpoints"]
              if isinstance((run := checkpoint.get("values", {}).get("run")), dict)
              for event in run.get("events", [])]
    assert any(event["type"] == "selection_reused" and event["goalId"] == "g2" for event in events)
    assert record["storedState"]["todos"]["todo-created-1"]["startsAt"] == "2026-09-10T10:00:00+09:00"
    assert record["storedState"]["todos"]["todo-created-1"]["title"] == title
    assert all(record["storedState"]["todos"][key] == row for key, row in record["initialTodos"].items())
    assert "selectionCriteria" not in json.dumps(record["actorCalls"])


@pytest.mark.asyncio
async def test_fixture_allowlist_blocks_nonfixture_backend_and_records_no_cookie():
    r = runner()
    backend = r.ObservedFixture("robust")
    with pytest.raises(AttributeError, match="fixture"):
        await backend.request("https://backend.invalid", cookie="must-not-leak")
    await backend.create_todo("must-not-leak", {"title": "과제"})
    assert "must-not-leak" not in json.dumps(backend.events)
    assert backend.events[0]["after"]["todo-created-1"]["title"] == "과제"


@pytest.mark.asyncio
async def test_saved_trace_rescores_offline_deterministically_with_missing_records():
    r = runner()
    source = await r.run_suite(contract(creation_case()), versions=("v3",),
                               planner_factory=lambda observer: CreatePlanner())
    source = json.loads(json.dumps(source, ensure_ascii=False))
    saved = deepcopy(source)
    rescored = r.rescore(source)
    assert r.rescore(source) == rescored
    assert source == saved
    assert rescored["runs"][0]["results"][0]["score"] == source["runs"][0]["results"][0]["score"]
    source["runs"][0]["results"] = []
    missing = r.rescore(source)["runs"][0]
    assert missing["summary"]["total"] == 1
    assert missing["summary"]["missing"] == 1
    assert missing["summary"]["passed"] == 0
    source = deepcopy(saved)
    source["runs"][0]["results"][0]["question"] = "tampered"
    with pytest.raises(ValueError, match="query"):
        r.rescore(source)


@pytest.mark.asyncio
async def test_model_observer_keeps_inputs_outputs_usage_and_redacts_secrets():
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, LLMResult
    from serinder_agent.v3.planner import V3Planner
    r = runner()
    class Model:
        def with_structured_output(self, schema, **kwargs):
            self.schema = schema
            return self

        async def ainvoke(self, messages, config=None):
            raw = AIMessage(content="", usage_metadata={"input_tokens": 11, "output_tokens": 7, "total_tokens": 18})
            for callback in config["callbacks"]:
                callback.on_llm_end(LLMResult(generations=[[ChatGeneration(message=raw)]]), run_id="raw")
            return {"goals": [{"id": "g", "kind": "read", "description": "공지"}]}
    observer = r.Observer()
    planner = V3Planner(r.RecordingModel(Model(), observer, role="v3"))
    await planner.goals("공지", now=r.REFERENCE_NOW)
    event = observer.model_calls[0]
    assert event["input"]
    assert event["output"]["goals"][0]["kind"] == "read"
    assert event["usage"]["total_tokens"] == 18
    assert event["schema"]["properties"]["goals"]
    assert r.safe_json({"api_key": "secret", "total_tokens": 18}) == {"api_key": "[REDACTED]", "total_tokens": 18}


@pytest.mark.asyncio
async def test_model_observer_retries_transient_rate_limit_and_records_every_attempt():
    r = runner()

    class RateLimitError(Exception):
        pass

    class Model:
        def __init__(self):
            self.calls = 0

        async def ainvoke(self, messages, config=None):
            self.calls += 1
            if self.calls == 1:
                raise RateLimitError('retry later')
            return {'ok': True}

    async def no_sleep(_seconds):
        return None

    observer = r.Observer()
    policy = r.ProviderPolicy(retries=1, backoff_seconds=0, min_interval_seconds=0, sleeper=no_sleep)
    result = await r.RecordingModel(Model(), observer, role='test', policy=policy).ainvoke(['hello'])

    assert result == {'ok': True}
    assert [event['status'] for event in observer.model_calls] == ['retryable_error', 'received']
    assert [event['attempt'] for event in observer.model_calls] == [1, 2]
    assert observer.model_calls[0]['errorType'] == 'RateLimitError'


@pytest.mark.asyncio
async def test_unanswerable_virtual_hitl_is_unverifiable_and_blocks_comparison(monkeypatch):
    r = runner()

    def unavailable(*args, **kwargs):
        raise ValueError('fixture has no answer for this prompt')

    monkeypatch.setattr(r, '_safe_reply', unavailable)
    result = await r.run_suite(
        contract(creation_case()),
        versions=('v3',),
        planner_factory=lambda observer: CreatePlanner(),
    )
    record = result['runs'][0]['results'][0]

    assert record['runnerError'] == 'hitl_policy_unsupported'
    assert record['score']['passed'] is False
    assert record['score']['verdict'] == 'unverifiable'
    assert record['score']['failures'] == []
    assert record['score']['unverifiable'][-1] == 'hitl_policy_unsupported'
    assert 'hitl_policy_unsupported_observed' in result['protocol']['blockers']


def test_cli_defaults_dry_and_paid_gate_precedes_any_factory(tmp_path, capsys):
    r = runner()
    assert r.main([]) == 0
    dry = json.loads(capsys.readouterr().out)
    assert dry["mode"] == "dry"
    assert dry["total"] == 60
    assert dry["newModelCalls"] == 0
    assert dry["officialComparisonReady"] is False
    with pytest.raises(SystemExit) as exc:
        r.main(["--mode", "run", "--output", str(tmp_path / "result.json")])
    assert exc.value.code == 2
    assert "--allow-llm" in capsys.readouterr().err
    assert not (tmp_path / "result.json").exists()


@pytest.mark.asyncio
async def test_official_comparison_requires_both_full60():
    r = runner()
    ready = contract(creation_case())
    ready["officialComparisonReady"] = True
    with pytest.raises(ValueError, match="both.*60"):
        await r.run_suite(ready, official=True, router_factory=lambda observer: CreateRouter(),
                          planner_factory=lambda observer: CreatePlanner())


class UnsupportedRouter:
    judge_model = None

    async def plan(self, question, **kwargs):
        from serinder_agent.models import IntentPlan
        return IntentPlan(intent="unsupported", source="llm")


class UnsupportedPlanner:
    async def goals(self, question, **kwargs):
        from serinder_agent.v3.models import GoalPlan
        return GoalPlan(goals=[{"id": "g1", "kind": "unsupported", "description": question}])


@pytest.mark.asyncio
async def test_official_current_code_full60_runs_but_does_not_claim_manual_resolved():
    r = runner()
    frozen = json.loads(r.DEFAULT_MANIFEST.read_text())
    result = await r.run_suite(frozen, official=True,
                               router_factory=lambda observer: UnsupportedRouter(),
                               planner_factory=lambda observer: UnsupportedPlanner())
    assert [run["summary"]["total"] for run in result["runs"]] == [60, 60]
    assert result["protocol"]["baseline"] == "current-code-v2"
    assert result["protocol"]["executionComplete"] is True
    assert result["protocol"]["adjudicationReady"] is False
    assert result["protocol"]["officialComparisonReady"] is False
    assert "adjudication_pending" in result["protocol"]["blockers"]
    assert "preimplementation" not in json.dumps(result["protocol"])


def test_cli_journal_recovers_completed_case_after_real_graph_interruption(tmp_path, monkeypatch):
    import asyncio
    r = runner()
    output = tmp_path / "interrupted.json"
    journal = tmp_path / "interrupted.json.journal.jsonl"
    snapshots = []
    actual_fsync = r.os.fsync
    def observe_fsync(fd):
        actual_fsync(fd)
        if journal.exists():
            snapshots.append(journal.read_bytes())
    monkeypatch.setattr(r.os, "fsync", observe_fsync)
    class InterruptAfterFirst(UnsupportedPlanner):
        async def goals(self, question, **kwargs):
            raise asyncio.CancelledError()
    count = 0
    def planner(observer):
        nonlocal count
        count += 1
        return UnsupportedPlanner() if count == 1 else InterruptAfterFirst()
    # Replace only the external model factory; graph, fixture, CLI and disk are real.
    monkeypatch.setattr(r, "paid_factories", lambda config: (lambda observer: UnsupportedRouter(), planner))
    with pytest.raises(asyncio.CancelledError), r.offline_network_guard():
        r.main(["--mode", "run", "--allow-llm", "--versions", "v3", "v2", "--output", str(output)])
    assert journal.exists(), "a completed case must survive cancellation before suite return"
    lines = [json.loads(line) for line in journal.read_text().splitlines()]
    cases = [line for line in lines if line["type"] == "case"]
    assert len(cases) == 1
    assert cases[0]["record"]["caseId"] == "DC01"
    assert cases[0]["record"]["response"] is not None
    assert any(b'"type": "case"' in snapshot for snapshot in snapshots), "case must be flushed/fsynced"
    original = journal.read_bytes()
    def forbidden(*args, **kwargs):
        raise AssertionError("recovery must never execute a graph or construct models")
    monkeypatch.setattr(r, "paid_factories", forbidden)
    monkeypatch.setattr(r, "_run_case", forbidden)
    recovered = tmp_path / "recovered.json"
    with r.offline_network_guard():
        assert r.main(["--mode", "recover", "--source", str(journal), "--output", str(recovered)]) == 0
    payload = json.loads(recovered.read_text())
    assert payload["newModelCalls"] == 0
    assert payload["runState"] == "incomplete"
    assert payload["protocol"]["officialComparisonReady"] is False
    assert [run["summary"]["total"] for run in payload["runs"]] == [60, 60]
    assert [run["summary"]["missing"] for run in payload["runs"]] == [59, 60]
    assert payload["runs"][0]["results"][0]["response"] == cases[0]["record"]["response"]
    assert journal.read_bytes() == original
    with pytest.raises(SystemExit):
        r.main(["--mode", "recover", "--source", str(journal), "--output", str(recovered)])


def test_cli_existing_journal_blocks_model_construction(tmp_path, monkeypatch):
    r = runner()
    output = tmp_path / "result.json"
    journal = tmp_path / "result.json.journal.jsonl"
    journal.write_text("reserved evidence\n")
    def forbidden(*args, **kwargs):
        pytest.fail("existing journal must be rejected before model construction")
    monkeypatch.setattr(r, "paid_factories", forbidden)
    with pytest.raises(SystemExit):
        r.main(["--mode", "run", "--allow-llm", "--output", str(output)])
    assert journal.read_text() == "reserved evidence\n"


@pytest.mark.asyncio
async def test_journal_retains_repeats_tolerates_only_torn_tail_and_rejects_duplicates(tmp_path):
    r = runner()
    journal_path = tmp_path / "cases.jsonl"
    with r.CaseJournal(journal_path) as journal:
        source = await r.run_suite(contract(creation_case()), versions=("v3",), repeats=2,
                                   planner_factory=lambda observer: CreatePlanner(),
                                   on_start=journal.start, on_case=journal.case)
        journal.finish(source)
    original = journal_path.read_bytes()
    recovered = r.recover_journal(journal_path)
    assert recovered["runState"] == "complete"
    assert recovered["newModelCalls"] == 0
    assert [run["repeat"] for run in recovered["runs"]] == [1, 2]
    assert [run["summary"]["passed"] for run in recovered["runs"]] == [1, 1]
    for actual, expected in zip(recovered["runs"], source["runs"]):
        assert actual["results"][0]["backendEvents"] == expected["results"][0]["backendEvents"]
        assert actual["results"][0]["transcript"] == expected["results"][0]["transcript"]
        assert actual["results"][0]["storedState"] == expected["results"][0]["storedState"]
    assert journal_path.read_bytes() == original
    with pytest.raises(FileExistsError):
        with r.CaseJournal(journal_path):
            pytest.fail("exclusive creation must fail")
    lines = original.splitlines(keepends=True)
    torn = tmp_path / "torn.jsonl"
    torn.write_bytes(lines[0] + lines[1] + b'{"type": "case", "record": {"answer": "\xe3')
    partial = r.recover_journal(torn)
    assert partial["runState"] == "incomplete"
    assert partial["recovery"]["truncatedTail"] is True
    assert [run["summary"]["missing"] for run in partial["runs"]] == [0, 1]
    duplicate = tmp_path / "duplicate.jsonl"
    duplicate.write_bytes(lines[0] + lines[1] + lines[1])
    with pytest.raises(ValueError, match="duplicate"):
        r.recover_journal(duplicate)
    corrupt = tmp_path / "corrupt.jsonl"
    corrupt.write_bytes(lines[0] + b'not-json\n' + lines[1])
    with pytest.raises(ValueError):
        r.recover_journal(corrupt)


@pytest.mark.asyncio
async def test_case_callback_is_awaited_and_failure_stops_before_next_case():
    r = runner()
    seen = []
    def factory(observer):
        seen.append("factory")
        return CreatePlanner()
    async def start(payload):
        assert seen == []
        assert payload["runState"] == "incomplete"
        seen.append("start")
    async def case(record, *, version, repeat):
        assert record["response"]["status"] == "completed"
        assert record["storedState"]["todos"]["todo-created-1"]["title"] == "검증 과제"
        assert (version, repeat) == ("v3", 1)
        seen.append(record["caseId"])
        raise OSError("durable write failed")
    with pytest.raises(OSError, match="durable write failed"):
        await r.run_suite(contract(creation_case(), creation_case("C2")), versions=("v3",),
                          planner_factory=factory, on_start=start, on_case=case)
    assert seen == ["start", "factory", "C1"]


def test_cli_completed_journal_recovery_and_rescore_are_offline(tmp_path, monkeypatch):
    r = runner()
    manifest, output, recovered, rescored = (tmp_path / name for name in
                                            ("manifest.json", "run.json", "recovered.json", "rescored.json"))
    manifest.write_text(json.dumps(contract(creation_case())))
    monkeypatch.setattr(r, "paid_factories", lambda config: (lambda o: CreateRouter(), lambda o: CreatePlanner()))
    with r.offline_network_guard():
        assert r.main(["--mode", "run", "--allow-llm", "--manifest", str(manifest),
                       "--versions", "v3", "--output", str(output)]) == 0
    def forbidden(*args, **kwargs):
        raise AssertionError("pure evidence operation must not create models or enter a graph")
    monkeypatch.setattr(r, "paid_factories", forbidden)
    monkeypatch.setattr(r, "_run_case", forbidden)
    journal = Path(str(output) + ".journal.jsonl")
    with r.offline_network_guard():
        assert r.main(["--mode", "recover", "--source", str(journal), "--output", str(recovered)]) == 0
        assert r.main(["--mode", "rescore", "--source", str(recovered), "--output", str(rescored)]) == 0
    assert json.loads(recovered.read_text())["runs"] == json.loads(rescored.read_text())["runs"]
    assert json.loads(recovered.read_text())["runState"] == "complete"


@pytest.mark.asyncio
async def test_received_invalid_generation_is_not_confused_with_parsed_or_compiled_plan():
    r = runner()
    class InvalidPlanner(CreatePlanner):
        async def goals(self, question, **kwargs):
            return {"goals": "not-a-list"}
    result = await r.run_suite(contract(creation_case()), versions=("v3",),
                               planner_factory=lambda observer: InvalidPlanner())
    stages = result["runs"][0]["results"][0]["milestones"]
    assert stages["generationReturned"] is True
    assert stages["typedPlanObserved"] is False
    assert stages["compileObserved"] is False
    assert stages["generationFailed"] is True
    assert stages["unsupportedObserved"] is False


@pytest.mark.asyncio
async def test_unsupported_has_a_parsed_goal_but_no_execution_and_remains_in_denominator():
    r = runner()
    class UnsupportedPlanner(CreatePlanner):
        async def goals(self, question, **kwargs):
            from serinder_agent.v3.models import GoalPlan
            return GoalPlan(goals=[{"id": "g1", "kind": "unsupported", "description": question}])
    result = await r.run_suite(contract(creation_case()), versions=("v3",),
                               planner_factory=lambda observer: UnsupportedPlanner())
    record = result["runs"][0]["results"][0]
    assert record["milestones"]["typedPlanObserved"] is True
    assert record["milestones"]["unsupportedObserved"] is True
    assert record["milestones"]["firstToolCall"] is None
    assert record["score"]["passed"] is False
    assert result["runs"][0]["summary"]["total"] == 1


def test_cli_rejects_unwritable_destination_before_constructing_paid_models(tmp_path, monkeypatch):
    r = runner()
    def forbidden(config):
        raise AssertionError("invalid output must be rejected before constructing models")
    monkeypatch.setattr(r, "paid_factories", forbidden)
    with pytest.raises(SystemExit) as exc:
        r.main(["--mode", "run", "--allow-llm", "--output", str(tmp_path / "absent" / "result.json")])
    assert exc.value.code == 2


@pytest.mark.asyncio
async def test_natural_fields_reach_only_the_pending_turn_and_rejection_never_writes():
    r = runner()
    class ClarifyingPlanner(CreatePlanner):
        async def next_action(self, context):
            return {"kind": "create_todo", "goal_id": "g1"}

        async def interpret(self, reply, pending, context):
            return {"mode": "fields", "fields": {"title": reply}}
    case = creation_case()
    case["query"] = "할 일을 추가해줘"
    case["hitlReplies"] = {"fields": ["확인된 제목"], "approval": "거절"}
    case["expectedOutcome"] = {"status": "cancelled", "noMutation": True}
    result = await r.run_suite(contract(case), versions=("v3",),
                               planner_factory=lambda observer: ClarifyingPlanner())
    record = result["runs"][0]["results"][0]
    assert record["score"]["passed"] is True
    assert record["storedState"]["todos"] == record["initialTodos"]
    assert "확인된 제목" not in json.dumps(record["actorCalls"][0]["input"], ensure_ascii=False)
    assert record["transcript"][0]["resume"]["text"] == "확인된 제목"
    assert record["transcript"][1]["resume"]["approved"] is False
    assert record["response"]["status"] == "cancelled"


@pytest.mark.asyncio
async def test_offline_guard_also_covers_injected_factory_construction():
    r = runner()
    def factory(observer):
        socket.getaddrinfo("never-connect.invalid", 443)
        return CreatePlanner()
    result = await r.run_suite(contract(creation_case()), versions=("v3",), planner_factory=factory)
    record = result["runs"][0]["results"][0]
    assert record["runnerError"] == "runner_error:RuntimeError"
    assert record["milestones"]["graphEntered"] is False


@pytest.mark.asyncio
async def test_scorer_error_stays_unverifiable_in_the_denominator(monkeypatch):
    r = runner()
    def broken_scorer(case, record):
        raise TypeError("malformed evidence; do not publish provider details")
    monkeypatch.setattr(r, "score_case", broken_scorer)
    result = await r.run_suite(contract(creation_case()), versions=("v3",),
                               planner_factory=lambda observer: CreatePlanner())
    run = result["runs"][0]
    assert run["summary"]["total"] == 1
    assert run["summary"]["passed"] == 0
    assert run["results"][0]["score"]["verdict"] == "unverifiable"
    assert run["results"][0]["score"]["unverifiable"] == ["scorer_error:TypeError"]
    assert run["results"][0]["storedState"]["todos"]["todo-created-1"]


def test_cli_rescore_exports_offline_and_refuses_overwrite(tmp_path, monkeypatch):
    r = runner()
    frozen = contract(creation_case())
    source = {"schemaVersion": r.SCHEMA, "contract": frozen, "newModelCalls": 99,
              "runs": [{"version": "v3", "repeat": 1, "results": []}]}
    manifest, saved, output = (tmp_path / name for name in ("manifest.json", "saved.json", "rescored.json"))
    manifest.write_text(json.dumps(frozen), encoding="utf-8")
    saved.write_text(json.dumps(source), encoding="utf-8")
    def forbidden(*args, **kwargs):
        raise AssertionError("rescoring must never construct models or run graphs")
    monkeypatch.setattr(r, "paid_factories", forbidden)
    monkeypatch.setattr(r, "_run_case", forbidden)
    args = ["--mode", "rescore", "--manifest", str(manifest), "--source", str(saved), "--output", str(output)]
    assert r.main(args) == 0
    result = json.loads(output.read_text())
    assert result["newModelCalls"] == 0
    assert result["runs"][0]["summary"]["total"] == 1
    assert result["runs"][0]["summary"]["missing"] == 1
    before = output.read_bytes()
    with pytest.raises(SystemExit) as exc:
        r.main(args)
    assert exc.value.code == 2
    assert output.read_bytes() == before
    assert json.loads(saved.read_text()) == source
