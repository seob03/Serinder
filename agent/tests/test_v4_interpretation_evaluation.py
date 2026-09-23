"""The parser comparison scores semantics, not merely stable refusals."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

import pytest

from scripts.evaluate_v4_interpretation import (
    build_schedule, evaluate, load_cases, normalize, score_outcome, summarize,
)


CASES = [{
    "id": "W01", "category": "todo_write", "questions": ["장보기 Todo 만들어줘", "장보기 추가해줘"],
    "gold": [{"status": "resolved", "operation_count": 1, "kinds": ["create_todo"],
              "fields": {"0.inputs.title": "장보기"}}],
}]


def test_checked_in_fixture_has_sixty_cases_and_two_variants_each():
    path = Path(__file__).resolve().parents[1] / "evaluations/v4-interpretation-cases.json"
    fixture = load_cases(path)
    assert len(fixture["cases"]) == 60
    assert Counter(case["category"] for case in fixture["cases"]) == {
        "single_read": 10, "todo_write": 10, "schedule_write": 12,
        "missing_field": 6, "ambiguous": 4, "out_of_scope": 6,
        "mixed": 4, "multiple_goals": 4, "deadline_context": 4,
    }
    assert len(build_schedule(fixture["cases"], repeats=5, seed=42)) == 1800


def test_custom_fixture_rejects_content_bearing_case_identifiers(tmp_path):
    fixture = {"referenceNow": "2026-09-22T09:00:00+09:00", "timezone": "Asia/Seoul",
               "cases": [{**CASES[0], "id": "user-secret-title",
                          "questions": [*CASES[0]["questions"], "장보기 할 일 등록해줘"]}]}
    path = tmp_path / "private.json"
    path.write_text(json.dumps(fixture), encoding="utf-8")
    with pytest.raises(ValueError, match="case id"):
        load_cases(path)


def test_unsupported_every_time_is_consistent_but_incorrect():
    records = [{"case_id": "W01", "variant": 0, "parser": "atomic", "repeat": i,
                "outcome": {"status": "unsupported", "operation_count": 0, "kinds": []},
                "passed": False, "signature": "unsupported", "latency_ms": 1,
                "input_tokens": 0, "output_tokens": 0, "cache_tokens": 0, "retry_count": 0}
               for i in range(5)]
    summary = summarize(records, CASES)
    assert summary["atomic"]["accuracy"] == 0
    assert summary["atomic"]["repeat_consistency"] == 1
    assert summary["atomic"]["false_rejection_rate"] == 1


def test_scoring_requires_status_count_kind_and_key_fields():
    expected = CASES[0]["gold"]
    correct = {"status": "resolved", "operation_count": 1, "kinds": ["create_todo"],
               "operations": [{"inputs": {"title": "장보기"}}]}
    assert score_outcome(correct, expected)
    assert not score_outcome({**correct, "operations": [{"inputs": {"title": "쇼핑"}}]}, expected)
    assert not score_outcome({**correct, "operation_count": 2}, expected)


def test_schedule_balances_arms_and_is_repeatable():
    first = build_schedule(CASES, repeats=3, seed=42)
    assert first == build_schedule(CASES, repeats=3, seed=42)
    assert len(first) == 12
    for pair in range(0, len(first), 2):
        assert {first[pair]["parser"], first[pair + 1]["parser"]} == {"legacy", "atomic"}
        assert (first[pair]["case_id"], first[pair]["variant"], first[pair]["repeat"]) == (
            first[pair + 1]["case_id"], first[pair + 1]["variant"], first[pair + 1]["repeat"])


@pytest.mark.asyncio
async def test_evaluation_includes_failed_arm_and_does_not_emit_question():
    async def legacy(_question, _context, _model):
        raise ValueError("sensitive question should never reach output")

    async def atomic(_question, _context, _model):
        return {"status": "resolved", "operations": [{"kind": "create_todo", "inputs": {"title": "장보기"}}]}

    result = await evaluate(CASES, repeats=1, seed=42, model=object(),
                            parsers={"legacy": legacy, "atomic": atomic})
    assert len(result["records"]) == 4
    assert result["summary"]["legacy"]["error_rate"] == 1
    assert result["summary"]["atomic"]["accuracy"] == 1
    assert "question" not in str(result)
    assert "sensitive question" not in str(result)
    assert "장보기" not in str(result)


def test_normalize_partially_supported_keeps_supported_operation_count():
    value = {"status": "partially_supported", "supported_operations": [
        {"kind": "create_todo", "inputs": {"title": "장보기"}}],
        "unsupported_parts": [{"status": "unsupported", "category": "out_of_scope", "request_excerpt": "메뉴"}]}
    outcome = normalize(value)
    assert outcome["status"] == "partially_supported"
    assert outcome["operation_count"] == 1
    assert outcome["kinds"] == ["create_todo"]
