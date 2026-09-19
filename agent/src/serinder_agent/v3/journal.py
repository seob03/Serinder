"""Durable, owner-scoped mutation attempt metadata for v3."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
from threading import Lock


class MutationJournal:
    """Record attempts before external writes; reservation is not proof of success.

    Callers supply an owner hash, never an authentication cookie. Payloads are
    stored only as fingerprints. A retained connection also supports :memory:;
    the lock serializes access to that connection, and SQLite arbitrates writes
    from other journal instances. Call close() when the store is no longer used.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self._connection = sqlite3.connect(str(path), check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        with self._connection:
            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS v3_mutation_journal (
                    owner TEXT NOT NULL,
                    thread_id TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    action_id TEXT NOT NULL,
                    payload_fingerprint TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (
                        status IN ('reserved', 'succeeded', 'failed', 'unknown')
                    ),
                    result_json TEXT,
                    PRIMARY KEY (owner, thread_id, run_id, action_id)
                )
                """
            )

    def close(self) -> None:
        """Release the retained SQLite connection."""

        with self._lock:
            self._connection.close()

    def reserve(
        self, owner: str, thread_id: str, run_id: str, action_id: str, payload: dict
    ) -> bool:
        """Commit an attempt exactly once; changed payloads require new intent.

        Existing reservations, including unresolved attempts after a restart,
        never authorize a retry. The commit completes before True is returned.
        """

        identity = (owner, thread_id, run_id, action_id)
        fingerprint = payload_fingerprint(payload)
        with self._lock, self._connection:
            cursor = self._connection.execute(
                """
                INSERT INTO v3_mutation_journal
                    (owner, thread_id, run_id, action_id, payload_fingerprint, status)
                VALUES (?, ?, ?, ?, ?, 'reserved')
                ON CONFLICT (owner, thread_id, run_id, action_id) DO NOTHING
                """,
                (*identity, fingerprint),
            )
            if cursor.rowcount == 1:
                return True
            row = self._select(identity)
            if row["payload_fingerprint"] != fingerprint:
                raise ValueError("payload differs from the reserved action")
            return False

    def get(self, owner: str, thread_id: str, run_id: str, action_id: str) -> dict | None:
        """Return detached metadata for this owner's attempt, if it exists."""

        with self._lock:
            row = self._select((owner, thread_id, run_id, action_id))
        if row is None:
            return None
        record = dict(row)
        result_json = record.pop("result_json")
        record["result"] = json.loads(result_json) if result_json is not None else None
        return record

    def finish(
        self,
        owner: str,
        thread_id: str,
        run_id: str,
        action_id: str,
        status: str,
        *,
        result: dict | None = None,
    ) -> None:
        """Record a call/read-back outcome without authorizing another write.

        Only reserved -> succeeded/failed/unknown and unknown -> succeeded/failed
        transitions are allowed. Repeating the same outcome is a no-op; omitting
        result on a repeated finish preserves the original evidence. Conflicting
        terminal outcomes or results raise ValueError. Missing reservations do too.

        Result must be credential-free ledger metadata, not raw HTTP responses.
        Known auth fields are rejected recursively; callers remain responsible
        for secrets embedded in arbitrary text or supplied under unrelated keys.
        """

        if status not in {"succeeded", "failed", "unknown"}:
            raise ValueError("unsupported mutation status")
        result_json = _canonical_json(result, reject_auth=True) if result is not None else None
        identity = (owner, thread_id, run_id, action_id)
        with self._lock, self._connection:
            # Acquire the database write lock before reading the current state,
            # including when another MutationJournal owns a separate connection.
            self._connection.execute("BEGIN IMMEDIATE")
            row = self._select(identity)
            if row is None:
                raise ValueError("mutation has no reservation")
            if row["status"] == status:
                if result_json is not None and row["result_json"] != result_json:
                    raise ValueError("result differs from the recorded outcome")
                return
            if row["status"] not in {"reserved", "unknown"}:
                raise ValueError("mutation status transition is not allowed")
            self._connection.execute(
                """
                UPDATE v3_mutation_journal SET status = ?, result_json = ?
                WHERE owner = ? AND thread_id = ? AND run_id = ? AND action_id = ?
                """,
                (status, result_json, *identity),
            )

    def delete_thread(self, owner: str, thread_id: str) -> None:
        """Delete this owner's thread ledger on chat deletion, never for retries."""

        with self._lock, self._connection:
            self._connection.execute(
                "DELETE FROM v3_mutation_journal WHERE owner = ? AND thread_id = ?",
                (owner, thread_id),
            )

    def _select(self, identity: tuple[str, str, str, str]) -> sqlite3.Row | None:
        return self._connection.execute(
            """
            SELECT * FROM v3_mutation_journal
            WHERE owner = ? AND thread_id = ? AND run_id = ? AND action_id = ?
            """,
            identity,
        ).fetchone()


def _canonical_json(value: dict, *, reject_auth: bool = False) -> str:
    if not isinstance(value, dict):
        raise TypeError("mutation metadata must be a JSON object")
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    _validate_keys(value, reject_auth=reject_auth)
    return encoded


def payload_fingerprint(payload: dict) -> str:
    """Hash canonical UTF-8 JSON, preserving array order and value types."""

    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _validate_keys(value: object, *, reject_auth: bool) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("mutation metadata requires string JSON object keys")
            normalized = key.casefold().replace("-", "").replace("_", "")
            if reject_auth and normalized in {
                "cookie", "cookies", "setcookie", "authorization", "proxyauthorization",
                "accesstoken", "refreshtoken", "idtoken", "apikey", "password", "clientsecret",
            }:
                raise ValueError("auth credentials must not be stored in mutation results")
            _validate_keys(item, reject_auth=reject_auth)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _validate_keys(item, reject_auth=reject_auth)
