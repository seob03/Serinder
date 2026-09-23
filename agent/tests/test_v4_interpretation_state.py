from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from serinder_agent.v4.interpretation_models import InterpretationOutput
from serinder_agent.v4.interpretation_state import InterpretationSnapshot, load_interpretation_snapshot
from serinder_agent.v4.presenter import present_interpretation


def _ambiguous():
    return InterpretationOutput.model_validate({"interpretation": {
        "status": "needs_clarification", "reason": "ambiguous_intent",
        "question": "어떤 변경을 원하세요?",
    }}).interpretation


def test_interpretation_snapshot_round_trip_and_legacy_detection():
    snapshot = InterpretationSnapshot(
        original_question="미팅 조정해줘", interpretation=_ambiguous(),
        reference_now=datetime(2026, 9, 23, tzinfo=ZoneInfo("Asia/Seoul")),
        timezone="Asia/Seoul", interrupt_id="scope-1",
    )
    restored = load_interpretation_snapshot(snapshot.model_dump(mode="json"))
    assert restored.stage == "interpretation"
    assert restored.interpretation.question == "어떤 변경을 원하세요?"
    assert load_interpretation_snapshot({"request": {"kind": "create_todo"}}) is None


def test_interpretation_snapshot_rejects_wrong_stage_or_extra_server_fields():
    snapshot = InterpretationSnapshot(
        original_question="미팅 조정해줘", interpretation=_ambiguous(),
        reference_now=datetime(2026, 9, 23, tzinfo=ZoneInfo("Asia/Seoul")),
        timezone="Asia/Seoul", interrupt_id="scope-1",
    ).model_dump(mode="json")
    snapshot["stage"] = "workflow"
    assert load_interpretation_snapshot(snapshot) is None
    snapshot["stage"] = "interpretation"
    snapshot["cookie"] = "secret"
    with pytest.raises(ValidationError):
        load_interpretation_snapshot(snapshot)


def test_clarification_uses_input_interaction_not_approval():
    response = present_interpretation(_ambiguous())
    assert response.status == "needs_input"
    assert response.interaction.kind == "provide_input"
    assert response.interaction.fields == ["interpretation_answer"]
    assert "어떤 변경" in response.message


def test_scope_confirmation_requires_separate_input():
    interpretation = InterpretationOutput.model_validate({"interpretation": {
        "status": "partially_supported",
        "supported_operations": [{"kind": "create_todo", "inputs": {"title": "장보기"}}],
        "unsupported_parts": [{"status": "unsupported", "category": "out_of_scope",
                               "request_excerpt": "갈비탕 메뉴 안내"}],
    }}).interpretation
    response = present_interpretation(interpretation)
    assert response.status == "needs_input"
    assert response.interaction.fields == ["supported_only"]
    assert "장보기" in response.message
    assert "갈비탕 메뉴 안내" in response.message
    assert "approved" not in response.model_dump_json()
