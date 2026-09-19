"""Blinded review contracts: real graphs/fixture, deterministic actors, no network."""
from copy import deepcopy
import hashlib
import hmac
import importlib
import json
from pathlib import Path
import socket
import sys

import pytest

AGENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT / "scripts"))

from test_graph_v3_e2e_runner import CreatePlanner, CreateRouter, contract, creation_case


@pytest.fixture(autouse=True)
def blocked_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("manual review tests forbid networking")
    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, forbidden)
    for name in ("getaddrinfo", "create_connection"):
        monkeypatch.setattr(socket, name, forbidden)


def api():
    assert (AGENT / "scripts/evaluation_manual_review.py").exists(), (
        "Unit D blinded semantic-review API is not implemented"
    )
    return importlib.import_module("evaluation_manual_review")


@pytest.fixture
async def fresh():
    import evaluate_graph_v3_e2e as runner
    case = creation_case()
    case["expectedOutcome"]["manualReview"] = [
        {"id": "display", "criterion": "표시된 생성 결과와 실제 저장 제목을 비교한다."},
        {"id": "preservation", "criterion": "기존 Todo가 보존되었는지 확인한다."},
    ]
    frozen = contract(case)
    # _run_case drives the real graphs, HITL, backend and scorer without git snapshots.
    with runner.offline_network_guard():
        runs = []
        # Two independent runs also exercise the same caseId across runIndex.
        # v2 reads are covered separately; its shared runner's approval path is
        # currently being repaired by the runner owner.
        for version, actor in (("v3", CreatePlanner), ("v3", CreatePlanner)):
            record = await runner._run_case(case, version, frozen, lambda o: actor(), runner.RunConfig())
            assert record["response"]["status"] == "completed"
            assert record["score"]["failures"] == []
            assert record["score"]["verdict"] == "unverifiable"
            assert record["storedState"]["todos"]["todo-created-1"]["title"] == "검증 과제"
            runs.append({"version": version, "results": [record], "summary": runner._summary([record])})
    return {"schemaVersion": runner.SCHEMA, "contract": frozen, "runs": runs, "newModelCalls": 0}


def make_review(packet, verdict="pass"):
    return {
        "schemaVersion": "t22-blinded-manual-review/1", "blinded": True,
        "reviewer": "offline-human-test-reviewer",
        "contractSha256": packet["contractSha256"], "traceSha256": packet["traceSha256"],
        "decisions": [
            {"reviewId": case["reviewId"], "criterionId": criterion["id"],
             "verdict": verdict, "rationale": "실제 생성된 Todo 제목과 표시 데이터를 대조함.",
             "evidence": [f"/cases/{index}/storedState/todos/todo-created-1/title",
                          f"/cases/{index}/transcript/1/data"]}
            for index, case in enumerate(packet["cases"]) for criterion in case["criteria"]
        ],
    }


def records(source):
    return [record for run in source["runs"] for record in run["results"]]


async def test_export_blinds_identity_but_keeps_factual_oracle_public_data_and_states(fresh):
    for record in records(fresh):
        record["actorCalls"] = [{"prompt": "PRIVATE-ACTOR-PLAN"}]
        record["response"]["metadata"]["private"] = "PRIVATE-RESPONSE-METADATA"
        for turn in record["transcript"]:
            turn["metadata"]["private"] = "PRIVATE-TURN-METADATA"
    packet = api().export_blinded_cases(fresh)
    assert packet["blinded"] is True
    assert len(packet["cases"]) == 2
    assert len({case["reviewId"] for case in packet["cases"]}) == 2
    serialized = json.dumps(packet, ensure_ascii=False)
    for forbidden in ("PRIVATE-", "graphVersion", "actorCalls", "planSteps", "runIndex",
                      "caseId", "version", "checkpoints", "score", "verdict", "requiredSteps"):
        assert forbidden not in serialized
    for case in packet["cases"]:
        assert case["query"] == "검증 과제 Todo 만들어줘"
        assert case["criteria"][0]["criterion"] == "표시된 생성 결과와 실제 저장 제목을 비교한다."
        assert case["oracle"]["fixture"] == fresh["contract"]["fixtureSnapshot"]
        assert case["oracle"]["referenceNow"] == "2026-09-07T09:00:00+09:00"
        assert "todo-created-1" not in case["initialTodos"]
        assert case["storedState"]["todos"]["todo-created-1"]["title"] == "검증 과제"
        assert case["transcript"][0]["hitlReply"] == "승인"
        assert case["transcript"][1]["data"][0]["todo"]["title"] == "검증 과제"
        assert "goalId" not in json.dumps(case["transcript"])
        assert "todo-created-1" in json.dumps(case["response"]["data"])


async def test_hashes_are_canonical_stable_and_export_has_no_shared_mutable_objects(fresh):
    import evaluate_graph_v3_e2e as runner
    original = deepcopy(fresh)
    packet = api().export_blinded_cases(fresh)
    assert packet == api().export_blinded_cases(deepcopy(fresh))
    assert packet["contractSha256"] == runner.digest(fresh["contract"])
    canonical = json.dumps(fresh, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert packet["traceSha256"] == hashlib.sha256(canonical.encode()).hexdigest()
    assert [c["reviewId"] for c in packet["cases"]] == sorted(c["reviewId"] for c in packet["cases"])
    packet["cases"][0]["storedState"]["todos"].clear()
    assert fresh == original


@pytest.mark.parametrize("verdict,want", [("pass", "pass"), ("fail", "fail"), ("unverifiable", "unverifiable")])
async def test_decisions_update_only_manual_obligations_and_preserve_raw_scores(fresh, verdict, want):
    original = deepcopy(fresh)
    packet = api().export_blinded_cases(fresh)
    review = make_review(packet, verdict)
    result = api().apply_manual_review(fresh, review)
    assert fresh == original
    assert result["manualReview"] == review
    assert result["manualReviewProvenance"]["traceSha256"] == packet["traceSha256"]
    assert result["newModelCalls"] == 0
    assert api().apply_manual_review(fresh, review) == result
    assert api().export_blinded_cases(fresh) == packet
    for before, after in zip(records(fresh), records(result)):
        assert after["originalRecordedScore"] == before["score"]
        assert after["automaticScore"] == before["score"]
        assert after["score"]["verdict"] == want
        assert after["score"]["stability"] == before["score"]["stability"]
        assert after["score"]["route"] == before["score"]["route"]
    for run in result["runs"]:
        assert run["summary"]["total"] == 1
        assert run["summary"]["verdictCounts"][want] == 1


async def test_partial_review_keeps_unreviewed_criteria_in_denominator(fresh):
    packet = api().export_blinded_cases(fresh)
    review = make_review(packet)
    review["decisions"] = review["decisions"][:1]
    result = api().apply_manual_review(fresh, review)
    assert len(records(result)) == 2
    assert all(record["score"]["verdict"] == "unverifiable" for record in records(result))
    assert sum(len(record["score"]["unverifiable"]) for record in records(result)) == 3


@pytest.mark.parametrize("defect", ["wrong_title", "approval_missing", "selection_missing"])
async def test_manual_pass_cannot_waive_automatic_failure_or_unknown_evidence(fresh, defect):
    from outcome_evaluator import score_case
    for record in records(fresh):
        if defect == "wrong_title":
            record["storedState"]["todos"]["todo-created-1"]["title"] = "다른 과제"
        elif defect == "approval_missing":
            record["transcript"][0].pop("hitlReply")
            record["transcript"][0].pop("resume", None)
        else:
            fresh["contract"]["cases"][0]["expectedOutcome"]["mutation"]["selectedTarget"] = True
        record["score"] = score_case(fresh["contract"]["cases"][0], record)
        assert record["score"]["failures"] or any(
            not marker.startswith("manual_review:") for marker in record["score"]["unverifiable"]
        )
    packet = api().export_blinded_cases(fresh)
    result = api().apply_manual_review(fresh, make_review(packet))
    for before, after in zip(records(fresh), records(result)):
        assert after["score"]["passed"] is False
        assert after["score"]["failures"] == before["score"]["failures"]
        assert after["score"]["unverifiable"] == [
            x for x in before["score"]["unverifiable"] if not x.startswith("manual_review:")
        ]


@pytest.mark.parametrize("defect", ["schema", "hash", "contract_hash", "reviewer", "blinded", "unknown_id",
    "unknown_criterion", "duplicate", "blank_rationale", "no_evidence", "unsupported_verdict",
    "wrong_case", "unknown_pointer", "negative_index", "metadata_pointer", "criterion_pointer",
    "root_pointer", "empty_evidence_value", "non_string_pointer", "oracle_only"])
async def test_rejects_unbound_or_unsupported_review_without_mutating_source(fresh, defect):
    packet = api().export_blinded_cases(fresh)
    review = make_review(packet)
    decision = review["decisions"][0]
    changes = {
        "schema": (review, "schemaVersion", "legacy/1"), "hash": (review, "traceSha256", "0" * 64),
        "contract_hash": (review, "contractSha256", "0" * 64), "reviewer": (review, "reviewer", " "),
        "blinded": (review, "blinded", False), "unknown_id": (decision, "reviewId", "unknown"),
        "unknown_criterion": (decision, "criterionId", "other"), "blank_rationale": (decision, "rationale", " "),
        "no_evidence": (decision, "evidence", []), "unsupported_verdict": (decision, "verdict", "yes"),
        "wrong_case": (decision, "evidence", ["/cases/1/transcript/1/answer"]),
        "unknown_pointer": (decision, "evidence", ["/cases/0/transcript/10/answer"]),
        "negative_index": (decision, "evidence", ["/cases/0/transcript/-1/answer"]),
        "metadata_pointer": (decision, "evidence", ["/cases/0/response/metadata"]),
        "criterion_pointer": (decision, "evidence", ["/cases/0/criteria/0/criterion"]),
        "root_pointer": (decision, "evidence", ["/cases/0"]),
        "empty_evidence_value": (decision, "evidence", ["/cases/0/transcript/0/data"]),
        "non_string_pointer": (decision, "evidence", [42]),
        "oracle_only": (decision, "evidence", ["/cases/0/oracle/fixture/notices"]),
    }
    if defect == "duplicate":
        review["decisions"].append(deepcopy(decision))
    else:
        target, key, value = changes[defect]
        target[key] = value
    before = deepcopy(fresh)
    with pytest.raises(ValueError):
        api().apply_manual_review(fresh, review)
    assert fresh == before


@pytest.mark.parametrize("changed_part", ["answer", "storedState", "contract", "score"])
async def test_old_review_cannot_bind_to_changed_source(fresh, changed_part):
    review = make_review(api().export_blinded_cases(fresh))
    if changed_part == "answer":
        fresh["runs"][0]["results"][0]["response"]["answer"] = "변경된 표시"
    elif changed_part == "storedState":
        fresh["runs"][0]["results"][0]["storedState"]["todos"].clear()
    elif changed_part == "contract":
        fresh["contract"]["cases"][0]["expectedOutcome"]["manualReview"][0]["criterion"] = "다른 기준"
    else:
        fresh["runs"][0]["results"][0]["score"]["unverifiable"].append("approval_unknown")
    with pytest.raises(ValueError):
        api().apply_manual_review(fresh, review)


async def test_original_fresh60_with_53_manual_cases_exports_and_finalizes_offline():
    module = api()
    import evaluate_graph_v3_e2e as runner
    frozen = json.loads(runner.DEFAULT_MANIFEST.read_text())
    assert len(frozen["cases"]) == 60
    assert sum(bool(case["expectedOutcome"].get("manualReview")) for case in frozen["cases"]) >= 53
    with runner.offline_network_guard():
        rows = [await runner._run_case(case, "v3", frozen, lambda o: CreatePlanner(), runner.RunConfig())
                for case in frozen["cases"]]
    source = {"schemaVersion": runner.SCHEMA, "contract": frozen,
              "runs": [{"version": "v3", "results": rows, "summary": runner._summary(rows)}]}
    packet = module.export_blinded_cases(source)
    assert len(packet["cases"]) >= 53
    # This checks review plumbing, not a claim that this deliberately simple actor
    # fulfills 60 distinct questions. All semantic judgments stay unknown.
    review = make_review(packet, "unverifiable")
    for index, case in enumerate(packet["cases"]):
        for decision in review["decisions"]:
            if decision["reviewId"] == case["reviewId"]:
                decision["evidence"] = [f"/cases/{index}/response/answer"]
    result = module.apply_manual_review(source, review)
    assert result["runs"][0]["summary"]["total"] == 60
    assert sum(result["runs"][0]["summary"]["verdictCounts"].values()) == 60
    assert [r["score"] for r in records(result)] == [r["score"] for r in rows]
    assert result["newModelCalls"] == 0


async def test_actual_v2_and_v3_notice_outputs_share_public_shape_without_plans():
    import evaluate_graph_v3_e2e as runner
    from test_graph_v3_execution import ScriptedPlanner, ref_of

    class NoticeRouter(CreateRouter):
        async def plan(self, question, **kwargs):
            from serinder_agent.models import IntentPlan
            return IntentPlan(intent="notice_list", toolCandidates=["academic_list"], source="llm")

        async def task_plan(self, request):
            from serinder_agent.task_plan import LLMTaskPlanDecision
            return LLMTaskPlanDecision(goal="notice_list", summary="공지 조회", confidence=1,
                                      steps=[{"id": "private-step", "kind": "academic_list", "args": {}}])

    case = {"id": "read", "query": "공지 목록 보여줘", "expectedOutcome": {
        "status": "completed", "manualReview": [{"id": "notice-display", "criterion": "공지 원문과 표시 결과를 비교한다."}]}}
    frozen = contract(case)
    planner = ScriptedPlanner("read", [{"kind": "list_notices", "goal_id": "g1"},
        lambda context: {"kind": "answer", "goal_id": "g1", "evidence": [{"ref": ref_of(context, "notice")}]}])
    with runner.offline_network_guard():
        rows = [await runner._run_case(case, version, frozen, lambda o: actor, runner.RunConfig())
                for version, actor in (("v2", NoticeRouter()), ("v3", planner))]
    assert all(row["response"]["status"] == "completed" for row in rows)
    source = {"schemaVersion": runner.SCHEMA, "contract": frozen,
              "runs": [{"version": row["version"], "results": [row]} for row in rows]}
    packet = api().export_blinded_cases(source)
    for case in packet["cases"]:
        outputs = case["response"]["data"]
        assert any("notice-svp" in json.dumps(output) for output in outputs)
        assert "private-step" not in json.dumps(case)
        assert "goalId" not in json.dumps(case)
        assert "planSteps" not in json.dumps(case)


async def test_actual_approval_proposals_keep_fields_and_omit_internal_routes(fresh):
    import evaluate_graph_v3_e2e as runner
    case = fresh["contract"]["cases"][0]
    with runner.offline_network_guard():
        interrupted_v2 = await runner._run_case(case, "v2", fresh["contract"],
            lambda o: CreateRouter(), runner.RunConfig(max_turns=1))
    assert interrupted_v2["response"]["status"] == "awaiting_approval"
    fresh["runs"][0]["results"][0] = interrupted_v2
    packet = api().export_blinded_cases(fresh)
    for record in packet["cases"]:
        proposal = record["transcript"][0]["proposedChanges"]
        assert proposal == [{"operation": "create", "fields": {"title": "검증 과제"}}]
        assert "todo_mutation" not in json.dumps(proposal)


async def test_public_data_siblings_are_retained_alongside_normalized_outputs(fresh):
    for row in records(fresh):
        row["response"]["data"]["publicSummary"] = "실제로 반환된 추가 표시 정보"
        row["response"]["data"]["metadata"] = {"planner": "PRIVATE-PLANNER"}
    packet = api().export_blinded_cases(fresh)
    for case in packet["cases"]:
        assert {"publicSummary": "실제로 반환된 추가 표시 정보"} in case["response"]["data"]
        assert "PRIVATE-PLANNER" not in json.dumps(case)


async def test_evidence_can_bind_whole_actual_state_and_rfc6901_escaped_keys(fresh):
    for row in records(fresh):
        row["storedState"]["todos"]["a/b~c"] = {"title": "포인터 검사"}
    packet = api().export_blinded_cases(fresh)
    review = make_review(packet)
    for decision in review["decisions"]:
        index = next(i for i, case in enumerate(packet["cases"]) if case["reviewId"] == decision["reviewId"])
        decision["evidence"] = [f"/cases/{index}/storedState", f"/cases/{index}/storedState/todos/a~1b~0c/title"]
    result = api().apply_manual_review(fresh, review)
    assert all(row["score"]["verdict"] == "pass" for row in records(result))


async def test_prior_raw_score_survives_application_to_rescored_source(fresh):
    for row in records(fresh):
        row["originalRecordedScore"] = {"verdict": "fail", "passed": False, "failures": ["old_rule"]}
    review = make_review(api().export_blinded_cases(fresh))
    result = api().apply_manual_review(fresh, review)
    for row in records(result):
        assert row["originalRecordedScore"]["failures"] == ["old_rule"]
        assert row["automaticScore"]["verdict"] == "unverifiable"
        assert row["score"]["verdict"] == "pass"


async def test_review_cannot_invent_an_unmarked_manual_obligation(fresh):
    for row in records(fresh):
        for assessment in (row["score"], row["score"]["outcome"]):
            assessment["unverifiable"].remove("manual_review:display")
    packet = api().export_blinded_cases(fresh)
    with pytest.raises(ValueError, match="pending"):
        api().apply_manual_review(fresh, make_review(packet))


@pytest.mark.parametrize("defect", ["duplicate_record", "missing_record", "unknown_record", "query"])
async def test_bad_source_identity_is_rejected_before_blinding(fresh, defect):
    run = fresh["runs"][0]
    if defect == "duplicate_record":
        run["results"].append(deepcopy(run["results"][0]))
    elif defect == "missing_record":
        run["results"].clear()
    elif defect == "unknown_record":
        run["results"][0]["caseId"] = "unknown"
    else:
        run["results"][0]["question"] = "원본이 아닌 질문"
    with pytest.raises(ValueError):
        api().export_blinded_cases(fresh)


async def test_public_hashes_do_not_reveal_run_identity_by_enumerating_known_cases(fresh):
    packet = api().export_blinded_cases(fresh)
    # A reviewer can infer case IDs from criterion text, and guess two run slots.
    # The publicly supplied integrity hash must not also serve as the ID key.
    guessed_ids = {hmac.new(bytes.fromhex(packet["traceSha256"]),
                           json.dumps([index, "C1"], ensure_ascii=False).encode(),
                           hashlib.sha256).hexdigest() for index in range(2)}
    assert guessed_ids.isdisjoint({case["reviewId"] for case in packet["cases"]})


async def test_returned_outer_error_is_not_lost_when_result_also_contains_output(fresh):
    for row in records(fresh):
        row["response"]["data"]["results"][0]["error"] = "사용자에게 반환된 저장 확인 오류"
    packet = api().export_blinded_cases(fresh)
    for case in packet["cases"]:
        assert case["response"]["data"][0]["reportedOutcome"]["error"] == "사용자에게 반환된 저장 확인 오류"
        assert case["response"]["data"][0]["todo"]["title"] == "검증 과제"
