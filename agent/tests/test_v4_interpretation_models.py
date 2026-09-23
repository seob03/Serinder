import pytest
from pydantic import ValidationError

from serinder_agent.v4.interpretation_models import InterpretationOutput


@pytest.mark.parametrize("payload", [
    {"status": "resolved", "operations": []},
    {"status": "resolved", "operations": [{"kind": "compound", "inputs": {"summary": "배치"}}]},
    {"status": "resolved", "operations": [{"kind": "work", "inputs": {}}]},
    {"status": "resolved", "operations": [{"kind": "list_todos", "inputs": {}, "request_id": "fake"}]},
    {"status": "unsupported", "category": "out_of_scope", "request_excerpt": "갈비탕 메뉴", "operations": []},
])
def test_invalid_interpretation_cannot_enter_workflow(payload):
    with pytest.raises(ValidationError):
        InterpretationOutput.model_validate({"interpretation": payload})


def test_supported_and_unsupported_parts_are_kept_separate():
    output = InterpretationOutput.model_validate({"interpretation": {
        "status": "partially_supported",
        "supported_operations": [{"kind": "create_todo", "inputs": {"title": "장보기"}}],
        "unsupported_parts": [{"status": "unsupported", "category": "out_of_scope",
                               "request_excerpt": "갈비탕 메뉴 안내"}],
    }})
    assert output.interpretation.supported_operations[0].kind == "create_todo"
    assert output.interpretation.unsupported_parts[0].category == "out_of_scope"
