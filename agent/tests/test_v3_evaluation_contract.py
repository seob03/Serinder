import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

AGENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT / "scripts"))

import evaluate_outcome_e2e as runner
from evaluate_llm_task_plan_e2e import load_cases
from outcome_evaluator import score_case

CONTRACT = AGENT / "evaluations/v3-비교-60문항-평가계약.json"


def _contract():
    assert CONTRACT.exists(), "새 v3 평가계약이 필요함"
    return json.loads(CONTRACT.read_text())


def test_contract_freezes_original_60_questions_reference_and_fixture():
    from evaluate_fixture_e2e import FixtureBackendClient

    contract = _contract()
    original = json.loads((AGENT / "evaluations/robust-dynamic-challenge-60-cases.json").read_text())
    assert [(c["id"], c["query"], c["category"]) for c in contract["cases"]] == [
        (c["id"], c["query"], c["category"]) for c in original
    ]
    assert len(contract["cases"]) == 60
    assert contract["referenceNow"] == "2026-09-07T09:00:00+09:00"
    assert contract["timezone"] == "Asia/Seoul"
    fixture = FixtureBackendClient(fixture_profile="robust")
    assert contract["fixtureSnapshot"] == {"notices": fixture.notices, "todos": fixture.todos}
    frozen_fixture = json.dumps(contract["fixtureSnapshot"], ensure_ascii=False,
                                sort_keys=True, separators=(",", ":")).encode()
    assert hashlib.sha256(frozen_fixture).hexdigest() == contract["fixtureDataSha256"]
    repository_sources = {
        name for name, source in contract["sources"].items()
        if source.get("repositoryRequired") is True
    }
    assert repository_sources == {"manifest", "fixture", "hitl"}
    for source in contract["sources"].values():
        assert len(source["sha256"]) == 64
        if source.get("repositoryRequired") is not True:
            continue
        path = AGENT.parent / source["path"]
        assert path.exists()
        assert hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"]


def test_contract_dates_come_from_delivered_reply_or_notice_and_audits_are_explicit():
    cases = {c["id"]: c for c in _contract()["cases"]}
    assert any(rule.get("constraints", {}).get("startsAt") == "2026-09-09T14:00" for rule in cases["DC02"]["expectedOutcome"]["replyConstraints"])
    assert cases["DC06"]["expectedOutcome"]["mutations"][1]["startsAt"] == "2026-09-08T18:00"
    assert any(rule.get("whenSelection") == {"type": "notice", "id": "notice-os"} for rule in cases["DC41"]["expectedOutcome"]["replyConstraints"])
    assert "dueDate" not in cases["DC51"]["expectedOutcome"]["mutations"][0]
    assert cases["DC51"]["expectedOutcome"]["mutations"][1]["startTime"] == "10:00"
    assert "startsAt" not in cases["DC59"]["expectedOutcome"]["mutations"][1]
    assert "duration" not in cases["DC59"]["expectedOutcome"]["mutations"][1]
    assert all(c["audit"]["status"] in {"verified", "manual_review"} for c in cases.values())
    assert all(c["audit"]["complete"] for c in cases.values())
    assert all(c["audit"]["expectationSources"] for c in cases.values())
    for cid in ["DC02", "DC06", "DC41", "DC51", "DC59"]:
        assert cases[cid]["audit"]["sources"]
        assert cases[cid]["audit"]["corrections"]
    assert _contract()["officialComparisonReady"] is True


def test_load_contract_preserves_its_policy_without_legacy_override():
    contract = _contract()
    cases = load_cases(CONTRACT)
    assert cases == contract["cases"]


def test_incomplete_contract_cannot_start_official_execution(tmp_path):
    contract = _contract()
    contract["cases"][0]["audit"]["status"] = "unverified"
    path = tmp_path / "incomplete.json"
    path.write_text(json.dumps(contract))
    with pytest.raises(ValueError, match="audit incomplete"):
        load_cases(path, require_audited=True)


def test_audited_manual_criteria_allow_fresh_execution_without_claiming_pass(tmp_path):
    path = tmp_path / "contract.json"
    path.write_text(json.dumps({"schemaVersion": "v3-evaluation-contract/1", "officialComparisonReady": True, "cases": [{
        "id": "C", "query": "일정 비교", "audit": {"status": "manual_review", "complete": True,
        "sources": [{"path": "fixture", "basis": "두 날짜의 의미"}]},
        "expectedOutcome": {"manualReview": [{"id": "comparison", "criterion": "공지 마감과 Todo 마감 차이를 사용자에게 반환", "reason": "동일 의미 표현은 문자열로 확정하지 않음"}]},
    }]}))
    cases = load_cases(path, require_audited=True)
    score = score_case(cases[0], {"response": {"status": "completed", "answer": "완료"}, "calls": []})
    assert score["verdict"] == "unverifiable"
    assert "manual_review:comparison" in score["unverifiable"]
    assert "expectation_audit_unverified" not in score["unverifiable"]


def test_all_60_audits_cover_original_goals_and_legacy_corrections():
    contract = _contract()
    for case in contract["cases"]:
        audit = case["audit"]
        assert audit["complete"]
        assert audit["requirements"]
        assert audit["sources"]
        assert audit["expectationSources"]
        assert not audit.get("pending")
        assert "fieldReplies" in case["hitlReplies"]
        if audit["status"] == "manual_review":
            assert all(item.get("id") and item.get("criterion") and item.get("reason") for item in case["expectedOutcome"]["manualReview"])


def test_empty_manual_criteria_cannot_bypass_audit_gate(tmp_path):
    path = tmp_path / "contract.json"
    path.write_text(json.dumps({"schemaVersion": "v3-evaluation-contract/1", "officialComparisonReady": True, "cases": [{
        "id": "C", "query": "원문", "audit": {"status": "manual_review", "complete": True, "sources": [{"path": "fixture"}]},
        "expectedOutcome": {"manualReview": []},
    }]}))
    with pytest.raises(ValueError, match="audit incomplete"):
        load_cases(path, require_audited=True)


def test_dc55_and_dc60_policy_handles_real_requested_slots_without_hidden_ids():
    from types import SimpleNamespace
    from evaluate_llm_task_plan_e2e import _safe_reply
    cases = {c["id"]: c for c in _contract()["cases"]}
    for cid in ("DC55", "DC60"):
        response = SimpleNamespace(status="needs_input", metadata={"missingFields": ["query_planner.from", "query_planner.to"]})
        reply, _ = _safe_reply(cases[cid], response, 0)
        assert "9월 7일" in reply and "9월 13일" in reply
    response.metadata = {"missingFields": ["todoId"]}
    reply, _ = _safe_reply(cases["DC55"], response, 0)
    assert "새로" in reply and "todo-" not in reply
    response.metadata = {"missingFields": ["search_notice.query"]}
    reply, _ = _safe_reply(cases["DC60"], response, 0)
    assert "운영체제 과제" in reply and "오후" not in reply
    assert any(rule.get("outcome", {}).get("noticeIds") == ["notice-os"] for rule in cases["DC60"]["expectedOutcome"]["replyConstraints"])
    assert any(rule.get("constraints", {}).get("dueDate") == "2026-09-09" for rule in cases["DC60"]["expectedOutcome"]["replyConstraints"])


def test_restore_legacy_trace_does_not_invent_state_from_successful_call():
    assert callable(getattr(runner, "restore_saved_replay", None))
    replay = runner.restore_saved_replay({
        "transcript": [{"status": "completed", "answer": "作成済み", "metadata": {}}],
        "calls": [{"tool": "todo_mutation", "operation": "create", "id": "new"}],
    })
    score = score_case({"expectedOutcome": {"mutation": {"operation": "create"}}}, replay)
    assert "stored_state_missing" in score["outcome"]["unverifiable"]


def test_rescore_is_offline_preserves_source_and_separates_original_score(monkeypatch):
    assert callable(getattr(runner, "rescore_saved_results", None))
    def forbidden(*args, **kwargs):
        raise AssertionError("재채점은 라우터나 그래프를 만들면 안 됨")
    monkeypatch.setattr(runner, "create_question_router", forbidden)
    monkeypatch.setattr(runner, "_drive_replay", forbidden)
    source = {"cases": [{"id": "C", "query": "원문"}], "replay": [{"version": "v2", "results": [{
        "caseId": "C", "question": "원문", "passed": True, "score": {"passed": True},
        "transcript": [{"status": "completed", "answer": "처리했어요", "metadata": {}}], "calls": [],
    }]}]}
    contract = {"cases": [{"id": "C", "query": "원문", "expectedOutcome": {"answerContains": ["마감"]}}]}
    before = copy.deepcopy(source)
    result = runner.rescore_saved_results(source, contract)
    assert source == before
    assert result["results"][0]["originalRecorded"]["passed"] is True
    assert result["results"][0]["corrected"]["verdict"] == "fail"
    contract["cases"][0]["query"] = "변경된 질문"
    with pytest.raises(ValueError, match="query"):
        runner.rescore_saved_results(source, contract)


@pytest.mark.asyncio
async def test_rescore_mode_never_creates_router_or_overwrites_existing_artifact(tmp_path, monkeypatch):
    from argparse import Namespace

    assert callable(getattr(runner, "rescore_markdown", None))
    source = {"cases": [{"id": "C", "query": "원문"}], "replay": [{"version": "v2", "results": [{
        "caseId": "C", "question": "원문", "passed": True,
        "transcript": [{"status": "completed", "answer": "마감 9월 9일", "metadata": {}}], "calls": [],
    }]}]}
    source_path = tmp_path / "원본.json"
    source_path.write_text(json.dumps(source))
    contract_path = tmp_path / "계약.json"
    contract_path.write_text(json.dumps({"cases": [{"id": "C", "query": "원문", "expectedOutcome": {"answerContains": ["9월 9일"]}}]}))
    def forbidden(*args, **kwargs):
        raise AssertionError("network router forbidden")
    monkeypatch.setattr(runner, "create_question_router", forbidden)
    args = Namespace(mode="rescore", saved_results=source_path, contract=contract_path,
                     json_out=tmp_path / "새결과.json", markdown_out=tmp_path / "새보고서.md")
    assert await runner._main(args) == 0
    result = json.loads(args.json_out.read_text())
    assert result["newModelCalls"] == 0
    assert result["results"][0]["finalAnswer"] == "마감 9월 9일"
    assert "원문" in args.markdown_out.read_text()
    with pytest.raises(FileExistsError):
        await runner._main(args)
    args.json_out = source_path
    args.markdown_out = tmp_path / "다른보고서.md"
    with pytest.raises(FileExistsError):
        await runner._main(args)
    assert json.loads(source_path.read_text()) == source


def test_rescore_refuses_changed_clock_and_duplicate_results():
    source = {"referenceNow": "2026-09-07T09:00:00+09:00", "cases": [{"id": "C", "query": "원문"}], "replay": [{"version": "v2", "results": []}]}
    contract = {"referenceNow": "2026-09-08T09:00:00+09:00", "cases": [{"id": "C", "query": "원문"}]}
    with pytest.raises(ValueError, match="referenceNow"):
        runner.rescore_saved_results(source, contract)


def _review_inputs(verdict="pass"):
    source = {"cases": [{"id": "C", "query": "비교해줘"}], "replay": [{"version": "v2", "results": [{
        "caseId": "C", "question": "비교해줘", "score": {"passed": False}, "calls": [],
        "transcript": [{"status": "completed", "answer": "공지 마감이 하루 빠릅니다", "metadata": {}}],
    }]}]}
    contract = {"cases": [{"id": "C", "query": "비교해줘", "audit": {"complete": True, "status": "manual_review"},
        "expectedOutcome": {"manualReview": [{"id": "comparison", "criterion": "두 마감 비교 반환", "reason": "표현 동등성"}]}}]}
    review = {"schemaVersion": "v3-blinded-manual-review/1", "contractSha256": "a" * 64, "traceSha256": "b" * 64,
              "reviewer": "독립 검토자", "blinded": True, "decisions": [{"runIndex": 0, "caseId": "C", "criterionId": "comparison",
              "verdict": verdict, "rationale": "독립 원문 날짜와 반환 문장의 차이를 대조함",
              "evidence": [{"pointer": "/replay/0/results/0/transcript/0/answer"}]}]}
    return source, contract, review


@pytest.mark.parametrize("verdict", ["pass", "fail", "unverifiable"])
def test_separate_blinded_decisions_resolve_only_named_manual_criterion(verdict):
    source, contract, review = _review_inputs(verdict)
    result = runner.rescore_saved_results(source, contract, manual_review=review,
                                          contract_sha256="a" * 64, trace_sha256="b" * 64)
    assert result["results"][0]["corrected"]["verdict"] == verdict
    assert result["results"][0]["originalRecorded"] == {"passed": False}
    assert result["manualReview"]["decisions"] == review["decisions"]


@pytest.mark.parametrize("change", ["hash", "unblinded", "no_evidence", "duplicate", "unknown_criterion", "unknown_case", "bad_pointer", "wrong_run"])
def test_manual_review_rejects_unbound_or_invalid_decisions(change):
    source, contract, review = _review_inputs()
    if change == "hash":
        review["traceSha256"] = "c" * 64
    elif change == "unblinded":
        review["blinded"] = False
    elif change == "no_evidence":
        review["decisions"][0]["evidence"] = []
    elif change == "duplicate":
        review["decisions"] *= 2
    elif change == "unknown_criterion":
        review["decisions"][0]["criterionId"] = "not-in-contract"
    elif change == "bad_pointer":
        review["decisions"][0]["evidence"][0]["pointer"] = "/replay/0/results/0/transcript/99/answer"
    elif change == "wrong_run":
        review["decisions"][0]["runIndex"] = 1
    else:
        review["decisions"][0]["caseId"] = "not-in-contract"
    with pytest.raises(ValueError, match="manual review"):
        runner.rescore_saved_results(source, contract, manual_review=review,
                                    contract_sha256="a" * 64, trace_sha256="b" * 64)


def test_manual_pass_cannot_waive_automatic_failure_or_missing_approval():
    source, contract, review = _review_inputs()
    case = contract["cases"][0]
    case["expectedOutcome"]["answerContains"] = ["실제 없는 조건"]
    record = source["replay"][0]["results"][0]
    record["calls"] = [{"tool": "todo_mutation", "operation": "create", "id": "new"}]
    score = runner.rescore_saved_results(source, contract, manual_review=review,
        contract_sha256="a" * 64, trace_sha256="b" * 64)["results"][0]["corrected"]
    assert score["verdict"] == "fail"
    assert "approval_order_missing" in score["unverifiable"]
    assert "manual_review:comparison" not in score["unverifiable"]
    assert score["outcome"]["verdict"] == "fail"


def test_missing_review_and_model_self_review_do_not_resolve_manual_criteria():
    source, contract, review = _review_inputs()
    source["replay"][0]["results"][0]["transcript"][0]["metadata"]["manualReview"] = review
    result = runner.rescore_saved_results(source, contract)
    assert result["results"][0]["corrected"]["verdict"] == "unverifiable"
    review["decisions"] = []
    result = runner.rescore_saved_results(source, contract, manual_review=review,
                                         contract_sha256="a" * 64, trace_sha256="b" * 64)
    assert result["results"][0]["corrected"]["verdict"] == "unverifiable"


def test_straightforward_persistence_goals_are_automated_not_blanket_manual():
    cases = {c["id"]: c for c in _contract()["cases"]}
    for cid in ("DC21", "DC22", "DC27"):
        assert cases[cid]["audit"]["status"] == "verified"
        assert not cases[cid]["expectedOutcome"].get("manualReview")
    for cid in ("DC30", "DC32", "DC51", "DC52"):
        assert cases[cid]["audit"]["status"] == "manual_review"
        assert len(cases[cid]["expectedOutcome"]["manualReview"]) == 1
    automated = [cid for cid, c in cases.items() if not c["expectedOutcome"].get("manualReview")]
    assert _contract()["readiness"]["automatedCaseIds"] == automated
    assert _contract()["readiness"]["manualCaseCount"] == 60 - len(automated)
    assert _contract()["readiness"]["executionReady"] is True
    assert _contract()["readiness"]["adjudicationComplete"] is False
