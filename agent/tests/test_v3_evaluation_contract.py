import hashlib
import json
import sys
from pathlib import Path

import pytest

AGENT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT / "scripts"))

from evaluate_graph_v3_e2e import load_cases
from outcome_evaluator import score_case

CONTRACT = AGENT / "evaluations/v3-비교-60문항-평가계약.json"


def _contract():
    assert CONTRACT.exists(), "새 v3 평가계약이 필요함"
    return json.loads(CONTRACT.read_text())


def test_contract_freezes_original_60_questions_reference_and_fixture():
    from v3_fixture import FixtureBackendClient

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
    from evaluate_graph_v3_e2e import _safe_reply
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
