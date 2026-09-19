from serinder_agent.chat_store import ChatStore
import pytest
import sqlite3


def test_chat_store_persists_rooms_and_typed_messages(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")

    created = store.create_thread("owner-a", title="이번 주 계획")
    store.append_message(created.thread_id, "owner-a", "human", "이번 주 일정 보여줘")
    store.append_message(
        created.thread_id,
        "owner-a",
        "tool",
        '{"scheduled": []}',
        name="planner_query",
        payload={"scheduled": []},
    )
    store.append_message(created.thread_id, "owner-a", "ai", "일정이 없어요.")

    rooms = store.list_threads("owner-a")
    messages = store.list_messages("owner-a", created.thread_id)

    assert rooms[0].thread_id == created.thread_id
    assert rooms[0].message_count == 3
    assert [message.role for message in messages] == ["human", "tool", "ai"]
    assert store.list_threads("owner-b") == []


def test_chat_store_rejects_cross_owner_access(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    created = store.create_thread("owner-a")

    assert store.get_thread("owner-b", created.thread_id) is None
    assert store.list_messages("owner-b", created.thread_id) == []


def test_chat_store_persists_graph_version_per_thread(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")

    created = store.create_thread("owner-a", title="동적 계획", graph_version="v2")
    loaded = store.get_thread("owner-a", created.thread_id)

    assert loaded is not None
    assert loaded.graph_version == "v2"


def test_chat_store_enriches_idempotent_message_payload(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    created = store.create_thread("owner-a")

    store.append_message(created.thread_id, "owner-a", "ai", "대기 중", message_id="ai:1")
    updated = store.append_message(
        created.thread_id,
        "owner-a",
        "ai",
        "완료",
        name="Serinder AI",
        payload={"status": "completed"},
        message_id="ai:1",
    )

    assert updated is not None
    assert updated.content == "완료"
    assert updated.payload == {"status": "completed"}


def test_v3_journal_persists_and_deletes_only_with_its_owner_thread(tmp_path):
    path = tmp_path / "journal.sqlite3"
    store = ChatStore(path)
    thread = store.create_thread("owner-a", graph_version="v3")
    assert thread.graph_version == "v3"
    store.v3_journal.reserve("owner-a", thread.thread_id, "run", "write", {"title": "과제"})
    store.v3_journal.reserve("owner-b", "other-thread", "run", "write", {"title": "다른 과제"})
    journal = store.v3_journal
    store.close()
    with pytest.raises(sqlite3.ProgrammingError):
        journal.get("owner-a", thread.thread_id, "run", "write")
    reopened = ChatStore(path)
    try:
        assert reopened.v3_journal.get("owner-a", thread.thread_id, "run", "write")["status"] == "reserved"
        assert not reopened.delete_thread("owner-b", thread.thread_id)
        assert reopened.v3_journal.get("owner-a", thread.thread_id, "run", "write")
        assert reopened.delete_thread("owner-a", thread.thread_id)
        assert reopened.v3_journal.get("owner-a", thread.thread_id, "run", "write") is None
        assert reopened.v3_journal.get("owner-b", "other-thread", "run", "write")
    finally:
        reopened.close()


def test_v3_journal_supports_in_memory_chat_store():
    store = ChatStore(":memory:")
    try:
        thread = store.create_thread("owner-a", graph_version="v3")
        store.v3_journal.reserve("owner-a", thread.thread_id, "run", "write", {})
        assert store.delete_thread("owner-a", thread.thread_id)
        assert store.v3_journal.get("owner-a", thread.thread_id, "run", "write") is None
    finally:
        store.close()
