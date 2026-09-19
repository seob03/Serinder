import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from threading import Barrier

import pytest

from serinder_agent.v3 import journal as journal_module


IDENTITY = ("owner-hash-a", "thread-1", "run-1", "action-1")
PAYLOAD = {"target_id": "todo-1", "changes": {"title": "과제"}}


def test_payload_fingerprint_is_canonical_utf8_json_sha256():
    from serinder_agent.v3.journal import payload_fingerprint

    payload = {"title": "과제", "target": {"b": 2, "a": 1}, "ids": [3, 1]}
    canonical = '{"ids":[3,1],"target":{"a":1,"b":2},"title":"과제"}'
    reordered = {"ids": [3, 1], "target": {"a": 1, "b": 2}, "title": "과제"}

    assert payload_fingerprint(payload) == hashlib.sha256(canonical.encode()).hexdigest()
    assert payload_fingerprint(reordered) == payload_fingerprint(payload)
    assert payload_fingerprint({**payload, "ids": [1, 3]}) != payload_fingerprint(payload)


@pytest.mark.parametrize("payload", [{"value": float("nan")}, {"value": float("inf")}])
def test_payload_fingerprint_rejects_non_json_numbers(payload):
    from serinder_agent.v3.journal import payload_fingerprint

    with pytest.raises(ValueError):
        payload_fingerprint(payload)


@pytest.mark.parametrize("payload", [[], None, "payload", {1: "one"}, {"nested": [{1: "one"}]}])
def test_fingerprint_rejects_non_objects_and_keys_that_json_would_coerce(payload):
    with pytest.raises(TypeError):
        journal_module.payload_fingerprint(payload)


@pytest.mark.parametrize("in_memory", [True, False])
def test_reserve_is_idempotent_and_get_returns_detached_metadata(tmp_path, in_memory):
    path = ":memory:" if in_memory else tmp_path / "nested" / "journal.sqlite3"
    with closing(journal_module.MutationJournal(path)) as journal:
        assert journal.get(*IDENTITY) is None
        assert journal.reserve(*IDENTITY, PAYLOAD) is True
        reordered = {"changes": {"title": "과제"}, "target_id": "todo-1"}
        assert journal.reserve(*IDENTITY, reordered) is False

        record = journal.get(*IDENTITY)
        assert tuple(record[key] for key in ("owner", "thread_id", "run_id", "action_id")) == IDENTITY
        assert record["status"] == "reserved"
        assert record["payload_fingerprint"] == journal_module.payload_fingerprint(PAYLOAD)
        assert record["result"] is None
        assert "payload" not in record
        record["status"] = "succeeded"
        assert journal.get(*IDENTITY)["status"] == "reserved"


def test_reserve_rejects_changed_payload_without_replacing_reservation():
    with closing(journal_module.MutationJournal(":memory:")) as journal:
        journal.reserve(*IDENTITY, PAYLOAD)
        original = journal.get(*IDENTITY)

        with pytest.raises(ValueError, match="payload"):
            journal.reserve(*IDENTITY, {**PAYLOAD, "target_id": "todo-2"})

        assert journal.get(*IDENTITY) == original
        assert journal.reserve(*IDENTITY, PAYLOAD) is False


@pytest.mark.parametrize("component", range(4))
def test_each_identity_component_scopes_reservations(component):
    other = list(IDENTITY)
    other[component] += "-other"
    with closing(journal_module.MutationJournal(":memory:")) as journal:
        journal.reserve(*IDENTITY, PAYLOAD)

        assert journal.get(*other) is None
        assert journal.reserve(*other, {"target_id": "todo-2"}) is True
        assert journal.get(*IDENTITY)["payload_fingerprint"] != journal.get(*other)["payload_fingerprint"]


@pytest.mark.parametrize("shared_connection", [True, False])
def test_concurrent_reserve_has_exactly_one_winner(tmp_path, shared_connection):
    workers = 8
    barrier = Barrier(workers)
    with ExitStack() as stack:
        if shared_connection:
            shared = stack.enter_context(closing(journal_module.MutationJournal(":memory:")))
            journals = [shared] * workers
        else:
            journals = [
                stack.enter_context(closing(journal_module.MutationJournal(tmp_path / "journal.sqlite3")))
                for _ in range(workers)
            ]

        def reserve(journal):
            barrier.wait(timeout=5)
            return journal.reserve(*IDENTITY, PAYLOAD)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            outcomes = list(pool.map(reserve, journals))

        assert outcomes.count(True) == 1
        assert outcomes.count(False) == workers - 1
        assert journals[0].get(*IDENTITY)["status"] == "reserved"


def test_reopen_preserves_reserved_attempt_and_never_retries(tmp_path):
    path = tmp_path / "journal.sqlite3"
    with closing(journal_module.MutationJournal(str(path))) as journal:
        assert journal.reserve(*IDENTITY, PAYLOAD) is True

    with closing(journal_module.MutationJournal(path)) as reopened:
        assert reopened.get(*IDENTITY)["status"] == "reserved"
        assert reopened.reserve(*IDENTITY, PAYLOAD) is False


@pytest.mark.parametrize("status", ["succeeded", "failed", "unknown"])
def test_finish_survives_reopen_and_does_not_enable_retry(tmp_path, status):
    path = tmp_path / "journal.sqlite3"
    result = {"todo_id": "todo-1", "readback": {"matched": status == "succeeded"}}
    with closing(journal_module.MutationJournal(path)) as journal:
        journal.reserve(*IDENTITY, PAYLOAD)
        assert journal.finish(*IDENTITY, status, result=result) is None
        result["readback"]["matched"] = "changed-after-finish"

    with closing(journal_module.MutationJournal(path)) as reopened:
        record = reopened.get(*IDENTITY)
        assert record["status"] == status
        assert record["result"] == {"todo_id": "todo-1", "readback": {"matched": status == "succeeded"}}
        record["result"]["readback"]["matched"] = "changed-after-get"
        assert reopened.get(*IDENTITY)["result"]["readback"]["matched"] is (status == "succeeded")
        assert reopened.reserve(*IDENTITY, PAYLOAD) is False
        with pytest.raises(ValueError, match="payload"):
            reopened.reserve(*IDENTITY, {"target_id": "todo-2"})
        # A caller may allocate a new action only for a new explicit user intent.
        assert reopened.reserve(*IDENTITY[:3], "new-explicit-intent", PAYLOAD) is True


@pytest.mark.parametrize("initial", ["succeeded", "failed"])
@pytest.mark.parametrize("next_status", ["succeeded", "failed", "unknown"])
def test_terminal_results_cannot_be_overwritten(initial, next_status):
    with closing(journal_module.MutationJournal(":memory:")) as journal:
        journal.reserve(*IDENTITY, PAYLOAD)
        journal.finish(*IDENTITY, initial, result={"todo_id": "todo-1", "verified": True})
        original = journal.get(*IDENTITY)

        if initial == next_status:
            journal.finish(*IDENTITY, next_status, result={"verified": True, "todo_id": "todo-1"})
            journal.finish(*IDENTITY, next_status)
            with pytest.raises(ValueError, match="result"):
                journal.finish(*IDENTITY, next_status, result={"todo_id": "todo-2"})
        else:
            with pytest.raises(ValueError, match="transition"):
                journal.finish(*IDENTITY, next_status, result={"todo_id": "todo-2"})

        assert journal.get(*IDENTITY) == original


@pytest.mark.parametrize("status", ["succeeded", "failed"])
def test_unknown_can_be_resolved_without_a_new_reservation(status):
    with closing(journal_module.MutationJournal(":memory:")) as journal:
        journal.reserve(*IDENTITY, PAYLOAD)
        journal.finish(*IDENTITY, "unknown", result={"reason": "response_lost"})
        assert journal.reserve(*IDENTITY, PAYLOAD) is False

        journal.finish(*IDENTITY, status, result={"readback": "confirmed"})

        assert journal.get(*IDENTITY)["status"] == status
        assert journal.get(*IDENTITY)["result"] == {"readback": "confirmed"}
        assert journal.reserve(*IDENTITY, PAYLOAD) is False


@pytest.mark.parametrize("status", ["reserved", "completed", "", "SUCCEEDED"])
def test_invalid_status_leaves_reservation_intact_and_connection_usable(tmp_path, status):
    path = tmp_path / "journal.sqlite3"
    with closing(journal_module.MutationJournal(path)) as journal:
        journal.reserve(*IDENTITY, PAYLOAD)
        original = journal.get(*IDENTITY)

        with pytest.raises(ValueError, match="status"):
            journal.finish(*IDENTITY, status, result={"todo_id": "todo-1"})

        with closing(journal_module.MutationJournal(path)) as reader:
            assert reader.get(*IDENTITY) == original
        journal.finish(*IDENTITY, "succeeded")
        assert journal.get(*IDENTITY)["status"] == "succeeded"


def test_invalid_result_does_not_partially_finish_attempt():
    with closing(journal_module.MutationJournal(":memory:")) as journal:
        journal.reserve(*IDENTITY, PAYLOAD)
        original = journal.get(*IDENTITY)

        with pytest.raises(TypeError):
            journal.finish(*IDENTITY, "succeeded", result={"unsupported": object()})

        assert journal.get(*IDENTITY) == original
        journal.finish(*IDENTITY, "failed")
        assert journal.get(*IDENTITY)["result"] is None


@pytest.mark.parametrize("result", [["not-an-object"], {"nested": [{1: "one"}]}])
def test_invalid_result_structure_leaves_attempt_reserved(result):
    with closing(journal_module.MutationJournal(":memory:")) as journal:
        journal.reserve(*IDENTITY, PAYLOAD)

        with pytest.raises(TypeError):
            journal.finish(*IDENTITY, "succeeded", result=result)

        assert journal.get(*IDENTITY)["status"] == "reserved"
        assert journal.get(*IDENTITY)["result"] is None


def test_finish_cannot_create_an_attempt_or_reach_another_owner():
    with closing(journal_module.MutationJournal(":memory:")) as journal:
        with pytest.raises(ValueError, match="reserv"):
            journal.finish(*IDENTITY, "succeeded")
        assert journal.get(*IDENTITY) is None

        journal.reserve(*IDENTITY, PAYLOAD)
        other_owner = ("other-owner-hash", *IDENTITY[1:])
        with pytest.raises(ValueError, match="reserv"):
            journal.finish(*other_owner, "failed")
        assert journal.get(*IDENTITY)["status"] == "reserved"
        assert journal.get(*other_owner) is None
        journal.reserve(*other_owner, PAYLOAD)
        journal.finish(*other_owner, "failed")
        assert journal.get(*IDENTITY)["status"] == "reserved"


@pytest.mark.parametrize("shared_connection", [True, False])
def test_conflicting_concurrent_finishes_preserve_the_first_result(tmp_path, shared_connection):
    barrier = Barrier(2)
    path = ":memory:" if shared_connection else tmp_path / "journal.sqlite3"
    with ExitStack() as stack:
        first = stack.enter_context(closing(journal_module.MutationJournal(path)))
        second = first if shared_connection else stack.enter_context(closing(journal_module.MutationJournal(path)))
        first.reserve(*IDENTITY, PAYLOAD)

        def finish(journal, status):
            barrier.wait(timeout=5)
            try:
                journal.finish(*IDENTITY, status, result={"outcome": status})
            except ValueError:
                return "rejected"
            return status

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(finish, first, "succeeded"), pool.submit(finish, second, "failed")]
            outcomes = [future.result() for future in futures]

        assert outcomes.count("rejected") == 1
        winner = next(outcome for outcome in outcomes if outcome != "rejected")
        assert first.get(*IDENTITY)["status"] == winner
        assert first.get(*IDENTITY)["result"] == {"outcome": winner}


def test_delete_thread_removes_all_its_attempts_but_preserves_other_owners_and_threads(tmp_path):
    path = tmp_path / "journal.sqlite3"
    removed = [IDENTITY, (*IDENTITY[:2], "run-2", "action-2")]
    preserved = [("other-owner-hash", *IDENTITY[1:]), (IDENTITY[0], "other-thread", *IDENTITY[2:])]
    with closing(journal_module.MutationJournal(path)) as journal:
        for identity in removed + preserved:
            journal.reserve(*identity, PAYLOAD)
        journal.finish(*IDENTITY, "unknown")

        assert journal.delete_thread(*IDENTITY[:2]) is None
        journal.delete_thread(*IDENTITY[:2])

    with closing(journal_module.MutationJournal(path)) as reopened:
        for identity in removed:
            assert reopened.get(*identity) is None
        for identity in preserved:
            assert reopened.get(*identity)["status"] == "reserved"


def test_journal_preserves_legacy_tables_and_does_not_store_raw_payload(tmp_path):
    path = tmp_path / "agent.sqlite3"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE chat_threads (thread_id TEXT PRIMARY KEY, title TEXT)")
        connection.execute("INSERT INTO chat_threads VALUES ('thread-1', 'existing chat')")

    with closing(journal_module.MutationJournal(path)) as journal:
        journal.reserve(*IDENTITY, {"private_content": "raw-payload-must-not-be-persisted"})
        journal.finish(*IDENTITY, "succeeded", result={"todo_id": "todo-1"})

    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("SELECT title FROM chat_threads").fetchone() == ("existing chat",)
        assert "raw-payload-must-not-be-persisted" not in "\n".join(connection.iterdump())


@pytest.mark.parametrize("key", ["Cookie", "Set-Cookie", "Authorization", "access_token", "refreshToken"])
def test_auth_credentials_in_result_metadata_are_rejected_without_persistence(tmp_path, key):
    path = tmp_path / "journal.sqlite3"
    with closing(journal_module.MutationJournal(path)) as journal:
        journal.reserve(*IDENTITY, PAYLOAD)
        with pytest.raises(ValueError, match="auth"):
            journal.finish(*IDENTITY, "unknown", result={"responses": [{"headers": {key: "raw-auth-secret"}}]})
        assert journal.get(*IDENTITY)["status"] == "reserved"

    with closing(sqlite3.connect(path)) as connection:
        assert "raw-auth-secret" not in "\n".join(connection.iterdump())
