from serinder_agent.v4.prompts import interpretation_messages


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
