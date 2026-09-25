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


def test_update_date_role_is_a_closed_semantic_choice():
    output = InterpretationOutput.model_validate({"interpretation": {
        "status": "resolved",
        "operations": [{
            "kind": "update_todo",
            "inputs": {
                "target_query": "장보기",
                "title": "주말 장보기",
                "date": "이번 주 금요일",
                "date_role": "placement",
            },
        }],
    }})

    operation = output.interpretation.operations[0]
    assert operation.inputs.date_role == "placement"

    with pytest.raises(ValidationError):
        InterpretationOutput.model_validate({"interpretation": {
            "status": "resolved",
            "operations": [{
                "kind": "update_todo",
                "inputs": {
                    "target_query": "장보기",
                    "date": "이번 주 금요일",
                    "date_role": "workday",
                },
            }],
        }})


def test_list_todo_completion_filter_uses_unambiguous_semantic_values():
    output = InterpretationOutput.model_validate({"interpretation": {
        "status": "resolved",
        "operations": [{
            "kind": "list_todos",
            "inputs": {"completion_filter": "incomplete_only"},
        }],
    }})

    operation = output.interpretation.operations[0]
    assert operation.inputs.completion_filter == "incomplete_only"

    with pytest.raises(ValidationError):
        InterpretationOutput.model_validate({"interpretation": {
            "status": "resolved",
            "operations": [{
                "kind": "list_todos",
                "inputs": {"completed": "only"},
            }],
        }})
