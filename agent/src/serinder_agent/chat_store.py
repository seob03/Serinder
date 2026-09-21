"""SQLite 기반 Agent 채팅방·메시지 저장소.

LangGraph ``MemorySaver``는 프로세스가 재시작되면 사라지므로, 사용자에게
보여줄 대화 기록은 별도 SQLite에 보존한다. 인증 Cookie 원문은 저장하지 않고
세션 식별자의 SHA-256만 owner key로 사용해 다른 계정의 thread 접근도 막는다.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from http.cookies import SimpleCookie
from pathlib import Path
import sqlite3
import threading
from typing import Any
import uuid

from .models import AgentMessage, AgentThread
from .v3.journal import MutationJournal


class ChatStore:
    """작은 동기 SQLite 저장소.

    Agent 요청의 DB 작업은 짧은 메타데이터·메시지 insert뿐이므로 별도 ORM 없이
    표준 라이브러리로 구성했다. ``check_same_thread=False``와 lock으로 FastAPI
    동시 요청에서도 한 연결을 안전하게 공유한다.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(str(self.path), check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.execute("PRAGMA journal_mode = WAL")
        self._initialize()
        self.v3_journal = MutationJournal(self.path)

    def close(self) -> None:
        """저장소 연결을 닫는다."""

        with self._lock:
            self.v3_journal.close()
            self._connection.close()

    def create_thread(
        self,
        owner_key: str,
        title: str | None = None,
        thread_id: str | None = None,
    ) -> AgentThread:
        """새 채팅방을 만들고 생성 시각을 기록."""

        active_owner = _require_owner(owner_key)
        active_id = _normalize_thread_id(thread_id, allow_empty=True) or uuid.uuid4().hex
        now = _utc_now()
        active_title = _normalize_title(title) or "새 채팅"
        with self._lock:
            self._connection.execute(
                "INSERT INTO chat_threads(thread_id, owner_key, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (active_id, active_owner, active_title, now, now),
            )
            self._connection.commit()
        return AgentThread(
            threadId=active_id,
            title=active_title,
            createdAt=_parse_timestamp(now),
            updatedAt=_parse_timestamp(now),
            messageCount=0,
        )

    def ensure_thread(
        self,
        owner_key: str,
        thread_id: str,
        title: str | None = None,
    ) -> AgentThread | None:
        """기존 owner thread를 반환하거나 없으면 지정 id로 생성.

        같은 id가 다른 owner에게 있으면 ``None``을 반환해 API가 404로 응답할
        수 있게 한다. 이 검사가 있어 thread id 추측만으로 기록을 읽을 수 없다.
        """

        active_owner = _require_owner(owner_key)
        active_id = _normalize_thread_id(thread_id)
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM chat_threads WHERE thread_id = ?",
                (active_id,),
            ).fetchone()
        if row is not None:
            return self._row_to_thread(row) if row["owner_key"] == active_owner else None
        try:
            return self.create_thread(
                active_owner,
                title=title,
                thread_id=active_id,
            )
        except sqlite3.IntegrityError:
            # 동시에 생성된 경우 owner를 다시 확인한다.
            return self.get_thread(active_owner, active_id)

    def get_thread(self, owner_key: str, thread_id: str) -> AgentThread | None:
        """owner가 일치하는 방 하나를 조회."""

        active_owner = _require_owner(owner_key)
        active_id = _normalize_thread_id(thread_id)
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM chat_threads WHERE thread_id = ? AND owner_key = ?",
                (active_id, active_owner),
            ).fetchone()
        return self._row_to_thread(row) if row is not None else None

    def list_threads(self, owner_key: str) -> list[AgentThread]:
        """최근 메시지가 있는 방부터 owner 전용 목록을 반환."""

        active_owner = _require_owner(owner_key)
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT t.*, COUNT(m.id) AS message_count
                FROM chat_threads t
                LEFT JOIN chat_messages m ON m.thread_id = t.thread_id
                WHERE t.owner_key = ?
                GROUP BY t.thread_id
                ORDER BY t.updated_at DESC
                """,
                (active_owner,),
            ).fetchall()
        return [self._row_to_thread(row) for row in rows]

    def mark_thread_comparison(
        self,
        owner_key: str,
        thread_id: str,
        comparison_id: str,
    ) -> bool:
        """Persist immutable comparison origin before graph execution starts."""
        active_owner = _require_owner(owner_key)
        active_id = _normalize_thread_id(thread_id)
        normalized_comparison_id = str(comparison_id).strip()
        if not normalized_comparison_id:
            raise ValueError("comparison_id must not be blank")
        with self._lock:
            cursor = self._connection.execute(
                """
                UPDATE chat_threads
                SET comparison_id = COALESCE(comparison_id, ?)
                WHERE thread_id = ? AND owner_key = ?
                """,
                (normalized_comparison_id, active_id, active_owner),
            )
            self._connection.commit()
        return cursor.rowcount > 0

    def is_comparison_thread(self, owner_key: str, thread_id: str) -> bool:
        """Check the durable room marker instead of mutable message history."""
        active_owner = _require_owner(owner_key)
        active_id = _normalize_thread_id(thread_id)
        with self._lock:
            row = self._connection.execute(
                """
                SELECT comparison_id FROM chat_threads
                WHERE thread_id = ? AND owner_key = ?
                """,
                (active_id, active_owner),
            ).fetchone()
        return bool(row is not None and row["comparison_id"])

    def append_message(
        self,
        thread_id: str,
        owner_key: str,
        role: str,
        content: str,
        *,
        name: str | None = None,
        payload: Any | None = None,
        message_id: str | None = None,
        created_at: datetime | None = None,
    ) -> AgentMessage | None:
        """owner 방에 human/ai/tool 메시지를 idempotent하게 추가."""

        active_owner = _require_owner(owner_key)
        if role not in {"human", "ai", "tool"}:
            raise ValueError("unsupported message role")
        thread = self.get_thread(active_owner, thread_id)
        if thread is None:
            return None
        active_id = message_id or uuid.uuid4().hex
        timestamp = _format_timestamp(created_at or datetime.now(timezone.utc))
        payload_json = json.dumps(payload, ensure_ascii=False, default=str) if payload is not None else None
        with self._lock:
            self._connection.execute(
                """
                INSERT OR IGNORE INTO chat_messages
                (id, thread_id, role, content, name, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (active_id, thread.thread_id, role, str(content), name, payload_json, timestamp),
            )
            # The graph emits a lightweight AIMessage before the HTTP layer
            # knows the final response envelope. Enrich that same id on the
            # second write so refresh can restore the complete AgentResponse.
            if role == "ai" and (name is not None or payload_json is not None):
                self._connection.execute(
                    """
                    UPDATE chat_messages
                    SET content = ?, name = COALESCE(?, name), payload_json = COALESCE(?, payload_json)
                    WHERE id = ? AND thread_id = ? AND role = 'ai'
                    """,
                    (str(content), name, payload_json, active_id, thread.thread_id),
                )
            self._connection.execute(
                "UPDATE chat_threads SET updated_at = ? WHERE thread_id = ? AND owner_key = ?",
                (timestamp, thread.thread_id, active_owner),
            )
            self._connection.commit()
            row = self._connection.execute(
                "SELECT * FROM chat_messages WHERE id = ? AND thread_id = ?",
                (active_id, thread.thread_id),
            ).fetchone()
        return self._row_to_message(row) if row is not None else None

    def list_messages(self, owner_key: str, thread_id: str) -> list[AgentMessage]:
        """owner 방의 메시지를 오래된 순으로 반환."""

        active_owner = _require_owner(owner_key)
        thread = self.get_thread(active_owner, thread_id)
        if thread is None:
            return []
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM chat_messages WHERE thread_id = ? ORDER BY created_at ASC, rowid ASC",
                (thread.thread_id,),
            ).fetchall()
        return [self._row_to_message(row) for row in rows]

    def rename_thread(self, owner_key: str, thread_id: str, title: str) -> AgentThread | None:
        """owner 방 제목을 수정."""

        active_owner = _require_owner(owner_key)
        active_title = _normalize_title(title)
        if not active_title:
            raise ValueError("title must not be blank")
        now = _utc_now()
        with self._lock:
            cursor = self._connection.execute(
                "UPDATE chat_threads SET title = ?, updated_at = ? WHERE thread_id = ? AND owner_key = ?",
                (active_title, now, _normalize_thread_id(thread_id), active_owner),
            )
            self._connection.commit()
            if cursor.rowcount == 0:
                return None
        return self.get_thread(active_owner, thread_id)

    def delete_thread(self, owner_key: str, thread_id: str) -> bool:
        """owner 방과 메시지를 함께 삭제."""

        active_owner = _require_owner(owner_key)
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM chat_threads WHERE thread_id = ? AND owner_key = ?",
                (_normalize_thread_id(thread_id), active_owner),
            )
            self._connection.commit()
            if cursor.rowcount > 0:
                self.v3_journal.delete_thread(active_owner, _normalize_thread_id(thread_id))
        return cursor.rowcount > 0

    def _initialize(self) -> None:
        with self._lock:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS chat_threads (
                    thread_id TEXT PRIMARY KEY,
                    owner_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    comparison_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chat_threads_owner_updated
                    ON chat_threads(owner_key, updated_at DESC);
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id TEXT PRIMARY KEY,
                    thread_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('human', 'ai', 'tool')),
                    content TEXT NOT NULL,
                    name TEXT,
                    payload_json TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(thread_id) REFERENCES chat_threads(thread_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_chat_messages_thread_created
                    ON chat_messages(thread_id, created_at);
                """
            )
            columns = {
                row["name"]
                for row in self._connection.execute(
                    "PRAGMA table_info(chat_threads)"
                ).fetchall()
            }
            if "comparison_id" not in columns:
                self._connection.execute(
                    "ALTER TABLE chat_threads ADD COLUMN comparison_id TEXT"
                )
            self._connection.commit()

    @staticmethod
    def _row_to_thread(row: sqlite3.Row) -> AgentThread:
        return AgentThread(
            threadId=row["thread_id"],
            title=row["title"],
            createdAt=_parse_timestamp(row["created_at"]),
            updatedAt=_parse_timestamp(row["updated_at"]),
            messageCount=int(row["message_count"] if "message_count" in row.keys() else 0),
        )

    @staticmethod
    def _row_to_message(row: sqlite3.Row) -> AgentMessage:
        payload = None
        if row["payload_json"]:
            try:
                payload = json.loads(row["payload_json"])
            except (TypeError, json.JSONDecodeError):
                payload = None
        return AgentMessage(
            id=row["id"],
            threadId=row["thread_id"],
            role=row["role"],
            content=row["content"],
            name=row["name"],
            payload=payload,
            createdAt=_parse_timestamp(row["created_at"]),
        )


def owner_key_from_cookie(cookie: str) -> str:
    """Cookie 원문 대신 세션 식별자의 안정적인 hash를 만든다."""

    raw_cookie = str(cookie or "").strip()
    parsed = SimpleCookie()
    try:
        parsed.load(raw_cookie)
    except Exception:
        parsed = SimpleCookie()
    session = parsed.get("JSESSIONID")
    identity = session.value if session is not None and session.value else raw_cookie
    if not identity:
        raise ValueError("cookie is required")
    return "sha256:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _require_owner(value: str) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        raise ValueError("owner key is required")
    return normalized


def _normalize_thread_id(value: str | None, *, allow_empty: bool = False) -> str:
    normalized = str(value or "").strip()
    if not normalized and allow_empty:
        return ""
    if not normalized or len(normalized) > 128:
        raise ValueError("invalid thread id")
    return normalized


def _normalize_title(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized[:80] or None


def _utc_now() -> str:
    return _format_timestamp(datetime.now(timezone.utc))


def _format_timestamp(value: datetime) -> str:
    active = value
    if active.tzinfo is None or active.utcoffset() is None:
        active = active.replace(tzinfo=timezone.utc)
    return active.astimezone(timezone.utc).isoformat()


def _parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


__all__ = ["ChatStore", "owner_key_from_cookie"]
