from datetime import datetime
from zoneinfo import ZoneInfo

from serinder_agent.v4.interpretation_models import InterpretationOutput
from serinder_agent.v4.interpretation_state import InterpretationSnapshot, load_interpretation_snapshot
from serinder_agent.v4.persistence import StateStore


def test_interpretation_state_isolated_by_owner_and_thread(tmp_path):
    store = StateStore(tmp_path / "agent.sqlite3")
    interpretation = InterpretationOutput.model_validate({"interpretation": {
        "status": "needs_clarification", "reason": "ambiguous_intent", "question": "언제요?",
    }}).interpretation
    snapshot = InterpretationSnapshot(
        original_question="미팅 변경해줘", interpretation=interpretation,
        reference_now=datetime(2026, 9, 23, tzinfo=ZoneInfo("Asia/Seoul")),
        timezone="Asia/Seoul", interrupt_id="input-1",
    )
    store.save("owner-a", "thread-a", snapshot)
    assert load_interpretation_snapshot(store.load("owner-a", "thread-a")).interrupt_id == "input-1"
    assert store.load("owner-b", "thread-a") is None
    assert store.load("owner-a", "thread-b") is None
    store.close()
