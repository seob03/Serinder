"""v4 snapshot과 operation ledger를 chat DB와 같은 SQLite에 영속화한다."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any
from uuid import uuid4

from pydantic import Field, StrictStr

from .executor import MutationLedger, OperationRecord
from .models import StrictModel
from .workflows import Candidate


class StateStore:
    """owner/thread별 최신 v4 state snapshot 저장소."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = _connect(self.path)
        _initialize(self._connection)

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def load(self, owner: str, thread_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT state_json FROM v4_states WHERE owner_key = ? AND thread_id = ?",
                (_required(owner, "owner"), _required(thread_id, "thread_id")),
            ).fetchone()
        return json.loads(row["state_json"]) if row is not None else None

    def save(self, owner: str, thread_id: str, state: Any) -> None:
        payload = _jsonable(state)
        _reject_credentials(payload)
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        now = _now()
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO v4_states(owner_key, thread_id, state_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(owner_key, thread_id) DO UPDATE SET
                    state_json = excluded.state_json,
                    updated_at = excluded.updated_at
                """,
                (_required(owner, "owner"), _required(thread_id, "thread_id"), encoded, now),
            )


class OperationKey(StrictModel):
    owner: StrictStr = Field(min_length=1)
    thread_id: StrictStr = Field(min_length=1)
    change_set_id: StrictStr = Field(min_length=1)
    operation_id: StrictStr = Field(min_length=1)


class Claim(StrictModel):
    token: StrictStr = Field(min_length=1)
    expires_at: StrictStr = Field(min_length=1)


class Ledger:
    """SQLite transaction으로 operation dispatch 소유권을 원자적으로 점유한다."""

    def __init__(self, path: str | Path, *, claim_seconds: int = 60):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.claim_seconds = claim_seconds
        self._lock = threading.RLock()
        self._connection = _connect(self.path)
        _initialize(self._connection)

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def claim(self, key: OperationKey) -> Claim | None:
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=self.claim_seconds)
        token = uuid4().hex
        values = _key_values(key)
        with self._lock:
            try:
                self._connection.execute("BEGIN IMMEDIATE")
                row = self._connection.execute(
                    """
                    SELECT claim_token, claim_expires_at, record_json
                    FROM v4_operations
                    WHERE owner_key = ? AND thread_id = ? AND change_set_id = ? AND operation_id = ?
                    """,
                    values,
                ).fetchone()
                if row is not None:
                    record = json.loads(row["record_json"]) if row["record_json"] else None
                    if record and record.get("status") in {"success", "failed", "unknown"}:
                        self._connection.rollback()
                        return None
                    active_expiry = _parse_time(row["claim_expires_at"])
                    if row["claim_token"] and active_expiry and active_expiry > now:
                        self._connection.rollback()
                        return None
                self._connection.execute(
                    """
                    INSERT INTO v4_operations(
                        owner_key, thread_id, change_set_id, operation_id,
                        claim_token, claim_expires_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(owner_key, thread_id, change_set_id, operation_id) DO UPDATE SET
                        claim_token = excluded.claim_token,
                        claim_expires_at = excluded.claim_expires_at,
                        updated_at = excluded.updated_at
                    """,
                    (*values, token, expires.isoformat(), now.isoformat()),
                )
                self._connection.commit()
            except Exception:
                self._connection.rollback()
                raise
        return Claim(token=token, expires_at=expires.isoformat())

    def record(self, key: OperationKey, outcome: dict[str, Any]) -> None:
        payload = _jsonable(outcome)
        _reject_credentials(payload)
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        terminal = payload.get("status") in {"success", "failed", "unknown"}
        values = _key_values(key)
        with self._lock, self._connection:
            self._connection.execute(
                """
                INSERT INTO v4_operations(
                    owner_key, thread_id, change_set_id, operation_id,
                    record_json, claim_token, claim_expires_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, NULL, NULL, ?)
                ON CONFLICT(owner_key, thread_id, change_set_id, operation_id) DO UPDATE SET
                    record_json = excluded.record_json,
                    claim_token = CASE WHEN ? THEN NULL ELSE v4_operations.claim_token END,
                    claim_expires_at = CASE WHEN ? THEN NULL ELSE v4_operations.claim_expires_at END,
                    updated_at = excluded.updated_at
                """,
                (*values, encoded, _now(), terminal, terminal),
            )

    def load(self, key: OperationKey) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                """
                SELECT record_json FROM v4_operations
                WHERE owner_key = ? AND thread_id = ? AND change_set_id = ? AND operation_id = ?
                """,
                _key_values(key),
            ).fetchone()
        return json.loads(row["record_json"]) if row is not None and row["record_json"] else None


class SqliteMutationLedger(MutationLedger):
    """executor의 ledger protocol을 SQLite record/claim에 연결한다."""

    def __init__(
        self,
        store: Ledger,
        *,
        owner: str,
        thread_id: str,
        change_set_id: str,
        candidates: list[Candidate] | None = None,
    ):
        super().__init__(candidates=candidates)
        self._store = store
        self._owner = owner
        self._thread_id = thread_id
        self._change_set_id = change_set_id

    def operation(self, operation_id: str) -> OperationRecord:
        if operation_id not in self._records:
            saved = self._store.load(self._key(operation_id))
            self._records[operation_id] = (
                OperationRecord.model_validate(saved)
                if saved is not None
                else OperationRecord(operation_id=operation_id)
            )
        return self._records[operation_id]

    def claim(self, operation_id: str) -> bool:
        return self._store.claim(self._key(operation_id)) is not None

    def persist(self, record: OperationRecord) -> None:
        self._store.record(self._key(record.operation_id), record.model_dump(mode="json"))

    def _key(self, operation_id: str) -> OperationKey:
        return OperationKey(
            owner=self._owner,
            thread_id=self._thread_id,
            change_set_id=self._change_set_id,
            operation_id=operation_id,
        )


def _connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(str(path), check_same_thread=False, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def _initialize(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS v4_states (
            owner_key TEXT NOT NULL,
            thread_id TEXT NOT NULL,
            state_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(owner_key, thread_id)
        );
        CREATE TABLE IF NOT EXISTS v4_operations (
            owner_key TEXT NOT NULL,
            thread_id TEXT NOT NULL,
            change_set_id TEXT NOT NULL,
            operation_id TEXT NOT NULL,
            record_json TEXT,
            claim_token TEXT,
            claim_expires_at TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(owner_key, thread_id, change_set_id, operation_id)
        );
        """
    )
    connection.commit()


def _jsonable(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _reject_credentials(value: Any, path: str = "state") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = str(key).casefold().replace("_", "")
            if any(secret in normalized for secret in (
                "cookie", "authorization", "password", "accesstoken", "refreshtoken", "secret",
            )):
                raise ValueError(f"credential field is not persistable: {path}.{key}")
            _reject_credentials(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_credentials(item, f"{path}[{index}]")


def _key_values(key: OperationKey) -> tuple[str, str, str, str]:
    return key.owner, key.thread_id, key.change_set_id, key.operation_id


def _required(value: str, label: str) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        raise ValueError(f"{label} is required")
    return normalized


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


__all__ = [
    "Claim",
    "Ledger",
    "OperationKey",
    "SqliteMutationLedger",
    "StateStore",
]
