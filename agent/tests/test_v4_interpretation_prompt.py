from serinder_agent.v4.prompts import interpretation_messages
from serinder_agent.v4.interpretation import CONNECTED_KINDS
from serinder_agent.v4.registry import WORKFLOWS


def test_interpretation_prompt_preserves_question_and_server_time():
    messages = interpretation_messages("컴네 복습을 24일 10시에 넣어줘", {
        "reference_now": "2026-09-23T09:00:00+09:00", "timezone": "Asia/Seoul",
        "cookie": "secret", "active_request_summary": "untrusted",
    })
    assert "set_schedule" in messages[0].content
    assert "create_todo" in messages[0].content
    assert "컴네 복습을 24일 10시에 넣어줘" in messages[1].content
    assert "2026-09-23T09:00:00+09:00" in messages[1].content
    assert "secret" not in messages[1].content
    assert "untrusted" not in messages[1].content


def test_registered_atomic_kinds_share_prompt_guidance_and_connection_flags():
    policy = interpretation_messages("질문")[0].content
    assert CONNECTED_KINDS == frozenset(
        kind for kind, spec in WORKFLOWS.items() if spec.connected
    )
    for kind, spec in WORKFLOWS.items():
        assert spec.interpretation_hint
        assert f"{kind}: {spec.interpretation_hint}" in policy


def test_interpretation_prompt_treats_move_wording_as_timetable_placement():
    policy = interpretation_messages("질문")[0].content

    assert "옮겨줘/배치해줘" in policy
    assert "date_role=placement" in policy
    assert "되묻지 않는다" in policy
    assert "clarification_answer는 새 목표가 아니라" in policy
