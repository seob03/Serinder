#!/usr/bin/env python3
"""Fresh v3 fixture runs and offline rescoring (no paid calls by default).

Python callers inject ``planner_factory(observer)``. The factory receives no
oracle/case policy and is called anew for every case.
CLI defaults to dry inspection; ``--mode run --allow-llm`` explicitly enables models.
Only the in-memory fixture backend is exposed to the graph.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import date, datetime
from enum import Enum
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from types import SimpleNamespace
from typing import Any, Callable
from unittest.mock import patch
import uuid

AGENT_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = AGENT_DIR.parent
for directory in (AGENT_DIR / "src", AGENT_DIR / "scripts"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from serinder_agent.observability import (
    evaluation_case_span,
    phoenix_tracing,
    record_evaluation_result,
)

from langchain_core.callbacks import BaseCallbackHandler
from langgraph.checkpoint.memory import MemorySaver

from v3_fixture import FixtureBackendClient, FIXTURE_COOKIE, REFERENCE_NOW
from outcome_evaluator import score_case
from serinder_agent.v3.selection import candidate_match as _displayed_candidate_matches

DEFAULT_MANIFEST = AGENT_DIR / "evaluations/v3-비교-60문항-평가계약.json"
SCHEMA = "graph-v3-fresh-e2e/1"
JOURNAL_SCHEMA = "graph-v3-case-journal/1"
WRITE_METHODS = {"create_todo", "update_todo", "delete_todo", "mutate_schedule"}
FIXTURE_METHODS = WRITE_METHODS | {
    "get_notice_list", "search_notices", "get_notice_detail",
    "get_planner_items", "get_todo_candidates",
}
SECRET_KEYS = {"cookie", "cookies", "authorization", "auth", "apikey", "openaiapikey",
               "secret", "password", "token", "accesstoken", "refreshtoken"}


def safe_json(value: Any) -> Any:
    """Snapshot known value types, redact credentials, retain token *counts*."""
    if hasattr(value, "model_dump"):
        return safe_json(value.model_dump(mode="python", by_alias=True))
    if isinstance(value, dict):
        return {str(key): "[REDACTED]" if re.sub(r"[^a-z]", "", str(key).lower()) in SECRET_KEYS
                else safe_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [safe_json(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return safe_json(value.value)
    if isinstance(value, str):
        value = re.sub(r"\bsk-[A-Za-z0-9_-]+", "[REDACTED]", value)
        return re.sub(r"(?i)\bBearer\s+[^\s\"']+", "Bearer [REDACTED]", value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    # Do not repr arbitrary clients/settings: these may contain credentials.
    return {"unserializedType": type(value).__name__}


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(safe_json(value), ensure_ascii=False,
                                     sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class RunConfig:
    model: str = "gpt-5.6-luna"
    reasoning_effort: str = "none"
    max_turns: int = 8
    max_model_calls: int = 32
    timeout_seconds: float = 180.0
    provider_retries: int = 3
    provider_backoff_seconds: float = 15.0
    provider_min_interval_seconds: float = 1.0

    def __post_init__(self):
        if self.max_turns < 1 or self.max_model_calls < 1 or self.timeout_seconds <= 0:
            raise ValueError("run limits must be positive")
        if (self.provider_retries < 0 or self.provider_backoff_seconds < 0
                or self.provider_min_interval_seconds < 0):
            raise ValueError("provider pacing values must be nonnegative")


class ProviderPolicy:
    """Shared sequential pacing and bounded retries for transient provider errors."""
    TRANSIENT_ERRORS = {"RateLimitError", "APIConnectionError", "APITimeoutError"}

    def __init__(self, *, retries=0, backoff_seconds=0, min_interval_seconds=0,
                 sleeper=asyncio.sleep):
        self.retries = retries
        self.backoff_seconds = backoff_seconds
        self.min_interval_seconds = min_interval_seconds
        self.sleeper = sleeper
        self._lock = asyncio.Lock()
        self._last_started: float | None = None

    async def before_attempt(self):
        async with self._lock:
            if self._last_started is not None:
                wait = self.min_interval_seconds - (time.monotonic() - self._last_started)
                if wait > 0:
                    await self.sleeper(wait)
            self._last_started = time.monotonic()

    def retryable(self, exc):
        return type(exc).__name__ in self.TRANSIENT_ERRORS

    async def wait_to_retry(self, attempt, exc):
        delay = self.backoff_seconds * (2 ** (attempt - 1))
        headers = getattr(getattr(exc, "response", None), "headers", {}) or {}
        try:
            retry_after = float(headers.get("retry-after", 0))
            retry_after_ms = float(headers.get("retry-after-ms", 0)) / 1000
            delay = max(delay, retry_after, retry_after_ms)
        except (TypeError, ValueError):
            pass
        if delay > 0:
            await self.sleeper(min(delay, 120.0))


class Observer:
    def __init__(self, max_model_calls: int = 32):
        self.model_calls: list[dict] = []
        self.actor_calls: list[dict] = []
        self.max_model_calls = max_model_calls
        self._seq = 0

    def sequence(self) -> int:
        self._seq += 1
        return self._seq


class _UsageRecorder(BaseCallbackHandler):
    """Capture raw provider responses even when the runnable returns parsed data."""
    def __init__(self, event):
        self.event = event

    def on_llm_end(self, response, **kwargs):
        usage = []
        for batch in response.generations:
            for generation in batch:
                message = getattr(generation, "message", None)
                self.event["rawOutputs"].append(safe_json(message or generation))
                item = getattr(message, "usage_metadata", None)
                if not item:
                    item = (getattr(message, "response_metadata", {}) or {}).get("token_usage")
                if item:
                    usage.append(safe_json(item))
        if usage:
            self.event["usage"] = {
                "input_tokens": sum(u.get("input_tokens", u.get("prompt_tokens", 0)) for u in usage),
                "output_tokens": sum(u.get("output_tokens", u.get("completion_tokens", 0)) for u in usage),
                "total_tokens": sum(u.get("total_tokens", 0) for u in usage),
            }


class RecordingModel:
    """Wrap structured runnables without changing their returned schema/value."""
    def __init__(self, model, observer: Observer, *, role: str, schema=None, policy=None):
        self.model, self.observer, self.role, self.schema = model, observer, role, schema
        self.policy = policy or ProviderPolicy()

    def with_structured_output(self, schema, **kwargs):
        return RecordingModel(self.model.with_structured_output(schema, **kwargs),
                              self.observer, role=self.role, schema=schema.model_json_schema(),
                              policy=self.policy)

    async def ainvoke(self, messages, config=None, **kwargs):
        for attempt in range(1, self.policy.retries + 2):
            if len(self.observer.model_calls) >= self.observer.max_model_calls:
                raise RuntimeError("model_call_limit")
            await self.policy.before_attempt()
            event = {"seq": self.observer.sequence(), "role": self.role, "schema": self.schema,
                     "input": safe_json(messages), "output": None, "rawOutputs": [], "usage": None,
                     "attempt": attempt}
            self.observer.model_calls.append(event)
            invoke_config = dict(config or {})
            invoke_config["callbacks"] = [*(invoke_config.get("callbacks") or []), _UsageRecorder(event)]
            started = time.monotonic()
            try:
                result = await self.model.ainvoke(messages, config=invoke_config, **kwargs)
                event.update(output=safe_json(result), status="received")
                return result
            except BaseException as exc:
                if self.policy.retryable(exc) and attempt <= self.policy.retries:
                    event.update(status="retryable_error", errorType=type(exc).__name__)
                    await self.policy.wait_to_retry(attempt, exc)
                    continue
                event.update(status="error", errorType=type(exc).__name__)
                raise
            finally:
                event["elapsedSeconds"] = time.monotonic() - started


class HITLPolicyUnsupported(ValueError):
    """The frozen virtual-user policy cannot answer the graph's visible prompt."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def _created_todo_reply(case, candidates, criteria, observation_context):
    context = observation_context or {}
    initial, current = context.get("initialTodos", {}), context.get("todos", {})
    created_ids = {str(event["output"]["id"]) for event in context.get("events", [])
                   if event.get("method") == "create_todo" and event.get("status") == "returned"
                   and isinstance(event.get("output"), dict) and event["output"].get("id")}
    created_ids.update(str(call["id"]) for call in context.get("calls", [])
                       if call.get("tool") == "todo_mutation" and call.get("operation") == "create" and call.get("id"))
    rows = [row for key, row in current.items() if key not in initial and str(key) in created_ids]
    title_answers = [value for key, value in case.get("hitlReplies", {}).get("fieldReplies", {}).items()
                     if key in {"title", "todoTitle", "newTitle"}]
    title_constraint = criteria.get("title", criteria.get("titleContains"))
    delivered_title = any(
        (isinstance(reply := turn.get("hitlReply"), str) and any(
            answer in reply and str(title_constraint) in answer for answer in title_answers))
        or (isinstance(reply, dict) and title_constraint is not None and any(
            reply.get(key) == title_constraint for key in ("title", "todoTitle", "newTitle")))
        for turn in context.get("transcript", []))
    active = {key: value for key, value in criteria.items() if key != "createdInRun"
              and (key not in {"title", "titleContains"} or delivered_title)}
    rows = [row for row in rows if all(str(value) in str(row.get("title") or "") if key == "titleContains"
                                     else row.get(key) == value for key, value in active.items())]
    matches = []
    for index, candidate in enumerate(candidates):
        if candidate.get("id") is not None:
            matches_row = lambda row: str(candidate["id"]) == str(row.get("id"))
        else:
            matches_row = lambda row: _displayed_candidate_matches(candidate, row)
        if any(matches_row(row) for row in rows):
            matches.append(index)
    if len(matches) == 1:
        candidate = candidates[matches[0]]
        if candidate.get("id") is not None or sum(_displayed_candidate_matches(candidate, row)
                                                  for row in current.values()) == 1:
            return f"{matches[0] + 1}번"
    return "방금 만든 Todo를 선택할게요." if matches else "해당 없음"


def _safe_reply(case: dict[str, Any], response: Any, field_index: int,
                observation_context: dict | None = None) -> tuple[str, int]:
    """케이스에 명시된 자연어 HITL 답변만 선택한다."""

    selection_type = response.metadata.get("selectionType")
    policy = case.get("hitlReplies")
    if not isinstance(policy, dict):
        raise ValueError(f"case-specific HITL reply missing: {case.get('id')}")
    if selection_type:
        criteria = (policy.get("selectionCriteria") or {}).get(selection_type)
        if criteria:
            candidates = response.metadata.get("candidateOptions", []) or []
            if selection_type == "todo" and criteria.get("createdInRun") is True:
                return _created_todo_reply(case, candidates, criteria, observation_context), field_index
            matches = [index for index, candidate in enumerate(candidates) if all(
                str(value) in str(candidate.get("title") or "") if key == "titleContains"
                else candidate.get(key) == value
                for key, value in criteria.items()
            )]
            return (f"{matches[0] + 1}번" if len(matches) == 1 else "해당 없음"), field_index
        target = (policy.get("selectionTargets") or {}).get(selection_type)
        if target is not None:
            candidates = response.metadata.get("candidateOptions", []) or []
            for index, candidate in enumerate(candidates):
                if str(candidate.get("id")) == str(target):
                    return f"{index + 1}번", field_index
            return "해당 없음", field_index
        selection = policy.get("selection") or {}
        reply = selection.get(selection_type) or selection.get("default")
        if not reply:
            raise ValueError(f"case-specific HITL reply missing: {case.get('id')} selection={selection_type}")
        return str(reply), field_index
    if response.status == "awaiting_approval":
        reply = policy.get("approval")
        if not reply:
            raise ValueError(f"case-specific HITL reply missing: {case.get('id')} approval")
        return str(reply), field_index
    if "fieldReplies" in policy:
        slots = response.metadata.get("missingFields") or []
        answers = []
        for slot in slots:
            values = policy["fieldReplies"]
            answer = values.get(slot) or values.get(str(slot).rsplit(".", 1)[-1])
            if not answer:
                raise ValueError(f"slot reply missing: {case.get('id')} slot={slot}")
            if answer not in answers:
                answers.append(str(answer))
        if not answers:
            raise ValueError(f"slot reply missing: {case.get('id')} missingFields")
        return " ".join(answers), field_index + 1
    replies = policy.get("fields") or []
    if field_index < len(replies):
        return str(replies[field_index]), field_index + 1
    if replies:
        return str(replies[-1]), field_index + 1
    raise ValueError(
        f"case-specific HITL reply exhausted: case={case.get('id')} fieldIndex={field_index}"
    )
class _ObservedActor:
    """Observe planning/replanning/HITL/observer boundaries, including injected ones."""
    def __init__(self, actor, observer):
        self.actor, self.observer = actor, observer

    def __getattr__(self, name):
        method = getattr(self.actor, name)
        if not inspect.iscoroutinefunction(method):
            return method

        async def invoke(*args, **kwargs):
            event = {"seq": self.observer.sequence(), "method": name,
                     "input": safe_json({"args": args, "kwargs": kwargs})}
            self.observer.actor_calls.append(event)
            try:
                output = await method(*args, **kwargs)
                event.update(status="returned", output=safe_json(output))
                return output
            except BaseException as exc:
                event.update(status="error", errorType=type(exc).__name__)
                raise
        return invoke


class ObservedFixture:
    """Closed in-memory backend surface; no HTTP client or production fallback."""
    def __init__(self, fixture_profile: str, observer: Observer | None = None):
        self._fixture = FixtureBackendClient(fixture_profile=fixture_profile)
        self.observer = observer or Observer()
        self.events: list[dict] = []

    @property
    def todos(self):
        return self._fixture.todos

    @property
    def notices(self):
        return self._fixture.notices

    @property
    def calls(self):
        return self._fixture.calls

    def __getattr__(self, name):
        if name not in FIXTURE_METHODS:
            raise AttributeError(f"non-fixture backend method blocked: {name}")
        method = getattr(self._fixture, name)

        async def invoke(*args, **kwargs):
            bound = inspect.signature(method).bind(*args, **kwargs)
            inputs = {key: value for key, value in bound.arguments.items() if key != "cookie"}
            event = {"seq": self.observer.sequence(), "method": name, "input": safe_json(inputs)}
            if name in WRITE_METHODS:
                event["before"] = deepcopy(self.todos)
            self.events.append(event)
            try:
                result = await method(*args, **kwargs)
                event.update(status="returned", output=safe_json(result))
                return result
            except BaseException as exc:
                event.update(status="error", errorType=type(exc).__name__)
                raise
            finally:
                if name in WRITE_METHODS:
                    event["after"] = deepcopy(self.todos)
        return invoke


def make_resume(response, reply: str | dict, version: str):
    # Mirror frontend buildResume/parseApproval, including unrecognized text.
    normalized = reply.strip().lower() if isinstance(reply, str) else None
    approval = (True if normalized in {"승인", "확인", "진행", "예", "네", "yes", "y"}
                else False if normalized in {"취소", "거절", "아니", "아니요", "no", "n"} else None)
    if version != "v3":
        raise ValueError("v3 evaluator only accepts v3 responses")
    token = response.metadata.get("interruptId")
    if not token:
        raise ValueError("v3 response missing interruptId")
    payload: dict[str, Any] = {"interruptId": token}
    kind = response.metadata.get("pendingKind")
    if isinstance(reply, dict):
        payload["fields"] = reply
    elif reply == "취소":
        payload["cancel"] = True
    elif match := re.fullmatch(r"(?:요청|의도)\s*변경\s*:\s*(.+)", reply, re.DOTALL):
        payload["intentChange"] = match[1].strip()
    elif kind == "approval" and approval is not None:
        payload["approved"] = approval
    elif kind == "selection" and (match := re.fullmatch(r"([1-9]\d*)\s*(?:번)?", reply)):
        selection = int(match[1])
        if not 1 <= selection <= len(response.metadata.get("candidates") or []):
            raise ValueError("HITL selection is outside displayed candidates")
        payload["selection"] = selection
    else:
        payload["text"] = reply
    return payload


def hitl_reply(case, response, version, field_index, fixture_snapshot, observation_context=None):
    """Apply the case policy and encode it exactly like the v3 frontend."""

    if version != "v3":
        raise ValueError("v3 evaluator only accepts v3 responses")
    metadata = deepcopy(response.metadata)
    candidates = deepcopy(metadata.get("candidates") or [])
    selection_type = metadata.get("selectionType")
    target = (case.get("hitlReplies", {}).get("selectionTargets") or {}).get(selection_type)
    if target is not None:
        current = observation_context or {}
        rows = (list((current.get("todos") or fixture_snapshot.get("todos", {})).values())
                if selection_type == "todo" else fixture_snapshot.get("notices", []))
        target_row = next((row for row in rows if str(row.get("id")) == str(target)), None)
        matches = [i for i, item in enumerate(candidates) if target_row
                   and _displayed_candidate_matches(item, target_row)]
        if not matches:
            raise HITLPolicyUnsupported("no_match")
        if len(matches) != 1:
            raise HITLPolicyUnsupported("ambiguous_match")
        indistinguishable = [row for row in rows if _displayed_candidate_matches(candidates[matches[0]], row)]
        if len(indistinguishable) != 1 or str(indistinguishable[0].get("id")) != str(target):
            raise HITLPolicyUnsupported("ambiguous_match")
        reply = f"{matches[0] + 1}번"
        return reply, make_resume(response, reply, version), field_index
    metadata["candidateOptions"] = candidates
    aliases = {"due_date": "dueDate", "course_name": "courseName"}
    metadata["missingFields"] = [mapped for key in metadata.get("missingFields", [])
                                 for mapped in (["from", "to"] if key == "period" else [aliases.get(key, key)])]
    view = SimpleNamespace(status=response.status, metadata=metadata)
    try:
        reply, next_index = _safe_reply(case, view, field_index, observation_context)
    except ValueError as exc:
        raise HITLPolicyUnsupported("policy_unsupported") from exc
    if selection_type:
        criteria = (case.get("hitlReplies", {}).get("selectionCriteria") or {}).get(selection_type)
        if criteria and reply in {"해당 없음", "방금 만든 Todo를 선택할게요."}:
            if criteria.get("createdInRun") is True:
                reason = "ambiguous_match" if reply.startswith("방금 만든") else "no_match"
                raise HITLPolicyUnsupported(reason)
            if reply.startswith("방금 만든"):
                raise HITLPolicyUnsupported("ambiguous_match")
            active = {key: value for key, value in criteria.items() if key != "createdInRun"}
            matches = [candidate for candidate in candidates if all(
                str(value) in str(candidate.get("title") or "") if key == "titleContains"
                else candidate.get(key) == value
                for key, value in active.items()
            )]
            raise HITLPolicyUnsupported("ambiguous_match" if len(matches) > 1 else "no_match")
    return reply, make_resume(response, reply, version), next_index


@contextmanager
def offline_network_guard(enabled=True):
    """Fail closed for injected/offline runs. Sequential runner only (global patch)."""
    def forbidden(*args, **kwargs):
        raise RuntimeError("network_disabled_without_allow_llm")
    with ExitStack() as stack:
        if enabled:
            for target in ("socket.socket.connect", "socket.socket.connect_ex",
                           "socket.create_connection", "socket.getaddrinfo"):
                stack.enter_context(patch(target, forbidden))
        yield


def validate_contract(contract):
    cases = contract.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("contract cases must be nonempty")
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)) or any(not case.get("query") for case in cases):
        raise ValueError("contract requires unique ids and original queries")
    if (contract.get("referenceNow") != REFERENCE_NOW.isoformat()
            or contract.get("timezone") != "Asia/Seoul" or contract.get("judge") != "off"):
        raise ValueError("contract must pin Sep 7 09:00 Asia/Seoul and Judge off")
    fixture = FixtureBackendClient(fixture_profile=contract["fixtureProfile"])
    if contract.get("fixtureSnapshot") != {"notices": fixture.notices, "todos": fixture.todos}:
        raise ValueError("raw fixture differs from frozen evaluation contract")


def load_cases(path: Path = DEFAULT_MANIFEST, *, limit: int | None = None,
               require_audited: bool = False) -> list[dict[str, Any]]:
    """v3 평가 계약에서 케이스와 검증된 HITL 정책을 읽는다."""

    contract = json.loads(path.read_text(encoding="utf-8"))
    cases = contract.get("cases") if isinstance(contract, dict) else None
    if contract.get("schemaVersion") != "v3-evaluation-contract/1" or not isinstance(cases, list) or not cases:
        raise ValueError(f"evaluation contract is empty or invalid: {path}")
    if len({case.get("id") for case in cases}) != len(cases):
        raise ValueError("evaluation contract case ids must be unique")
    if require_audited and (
        not contract.get("officialComparisonReady")
        or any(
            not (case.get("audit") or {}).get("complete")
            or not (case.get("audit") or {}).get("sources")
            or (case.get("audit") or {}).get("status") not in {"verified", "manual_review"}
            or ((case.get("audit") or {}).get("status") == "manual_review" and not all(
                item.get("id") and item.get("criterion") and item.get("reason")
                for item in ((case.get("expectedOutcome") or {}).get("manualReview") or [{}])
            ))
            for case in cases
        )
    ):
        raise ValueError("evaluation contract audit incomplete; official execution blocked")
    return deepcopy(cases[:limit] if limit else cases)


def code_snapshot():
    """Hash the current checkout used by both comparison arms."""
    files = sorted([*(AGENT_DIR / "src").rglob("*.py"), *(AGENT_DIR / "scripts").glob("*.py"),
                    AGENT_DIR / "pyproject.toml"])
    hashes = {str(path.relative_to(REPO_DIR)): hashlib.sha256(path.read_bytes()).hexdigest() for path in files}
    def git(*args):
        result = subprocess.run(["git", "-c", "core.fsmonitor=false", *args], cwd=REPO_DIR,
                                capture_output=True, check=False)
        return result.stdout if result.returncode == 0 else None
    head = git("rev-parse", "HEAD")
    diff = git("diff", "--binary", "HEAD", "--", "agent/src", "agent/scripts", "agent/pyproject.toml")
    return {"kind": "current-working-tree-inventory",
            "head": head.decode().strip() if head else None,
            "dirtyDiffSha256": hashlib.sha256(diff).hexdigest() if diff is not None else None,
            "fileHashes": hashes, "sourceTreeSha256": digest(hashes)}


def paid_factories(config: RunConfig):
    """Build the paid v3 planner only after an explicit paid gate."""
    from langchain_openai import ChatOpenAI
    from serinder_agent.config import Settings
    from serinder_agent.v3.planner import V3Planner

    settings = Settings()
    if not settings.openai_api_key or not settings.openai_api_key.strip():
        raise ValueError("paid run requires configured API credentials; no fallback")
    kwargs = {"api_key": settings.openai_api_key, "model": config.model, "max_retries": 0,
              "timeout": config.timeout_seconds}
    if config.model.lower().startswith("gpt-5.6"):
        kwargs["reasoning_effort"] = config.reasoning_effort
        if config.reasoning_effort != "none":
            kwargs["use_responses_api"] = True
    else:
        kwargs["temperature"] = 0

    policy = ProviderPolicy(
        retries=config.provider_retries,
        backoff_seconds=config.provider_backoff_seconds,
        min_interval_seconds=config.provider_min_interval_seconds,
    )

    def planner_factory(observer):
        return V3Planner(RecordingModel(ChatOpenAI(**kwargs), observer, role="v3.planner", policy=policy))
    return planner_factory


def _score(case, record):
    try:
        result = score_case(case, record)
    except Exception as exc:
        # Scoring failures must retain the run's evidence and denominator.
        result = {"passed": False, "verdict": "unverifiable", "failures": [],
                  "unverifiable": [f"scorer_error:{type(exc).__name__}"]}
    if record.get("runnerError") == "hitl_policy_unsupported":
        blocked_failures = list(result.get("failures") or [])
        result["failures"] = []
        result.setdefault("unverifiable", []).extend(
            f"blocked_by_hitl_policy:{failure}" for failure in blocked_failures
        )
        result.setdefault("unverifiable", []).append("hitl_policy_unsupported")
        result.update(passed=False, verdict="unverifiable")
    elif record.get("runnerError"):
        result["failures"].append(record["runnerError"])
        result.update(passed=False, verdict="fail")
    return safe_json(result)


def _missing(case, version):
    record = {"caseId": case["id"], "question": case["query"], "version": version,
              "runnerError": "missing_case", "response": None, "calls": [], "transcript": []}
    record["score"] = _score(case, record)
    return record


def _summary(records):
    total = len(records)
    passed = sum(record["score"]["passed"] for record in records)
    return {"total": total, "passed": passed, "passRate": passed / total if total else 0,
            "missing": sum(record.get("runnerError") == "missing_case" for record in records),
            "verdictCounts": {value: sum(record["score"]["verdict"] == value for record in records)
                              for value in ("pass", "fail", "unverifiable")}}


async def _run_case(case, version, contract, factory, config):
    from serinder_agent.v3.journal import MutationJournal
    observer = Observer(config.max_model_calls)
    client = ObservedFixture(contract["fixtureProfile"], observer)
    saver, journal = MemorySaver(), MutationJournal(":memory:")
    thread_id = f"u8-{version}-{case['id']}-{uuid.uuid4().hex}"
    record = {"caseId": case["id"], "question": case["query"], "version": version,
              "threadId": thread_id, "initialTodos": deepcopy(client.todos), "transcript": [],
              "response": None, "runnerError": None, "selectionDiagnostics": []}
    entered = False
    started = time.monotonic()

    async def drive():
        nonlocal entered
        actor = factory(observer)
        if getattr(actor, "judge_model", None) is not None:
            raise ValueError("Judge must be off")
        actor = _ObservedActor(actor, observer)
        question, resume, field_index = case["query"], None, 0
        if version != "v3":
            raise ValueError("v3 evaluator only accepts v3 runs")
        from serinder_agent.graph_v3 import run_agent_v3 as execute
        for turn in range(config.max_turns):
            kwargs = {"checkpointer": saver, "thread_id": thread_id, "resume": resume,
                      "now": REFERENCE_NOW, "planner": actor, "journal": journal}
            entered = True
            response = await execute(question, FIXTURE_COOKIE, client, **kwargs)
            record["response"] = safe_json(response)
            item = {**safe_json(response), "seq": observer.sequence(), "turn": turn,
                    "writeCallCount": sum(call.get("tool") in {"todo_mutation", "schedule_mutation"}
                                          for call in client.calls)}
            record["transcript"].append(item)
            if response.status not in {"needs_input", "awaiting_approval"}:
                return
            if turn + 1 == config.max_turns:
                record["runnerError"] = "hitl_turn_limit"
                return  # Do not record an answer as submitted when no resume will run.
            try:
                reply, resume, field_index = hitl_reply(case, response, version, field_index, contract["fixtureSnapshot"], {
                    "initialTodos": record["initialTodos"], "todos": client.todos,
                    "events": client.events, "transcript": record["transcript"],
                })
            except HITLPolicyUnsupported as exc:
                if response.metadata.get("pendingKind") == "selection":
                    record["selectionDiagnostics"].append({
                        "turn": turn,
                        "selectionType": response.metadata.get("selectionType"),
                        "outcome": exc.reason,
                    })
                record["runnerError"] = (f"hitl_selection_{exc.reason}"
                                         if exc.reason in {"no_match", "ambiguous_match"}
                                         else "hitl_policy_unsupported")
                record["runnerErrorDetail"] = exc.reason
                return
            if response.metadata.get("pendingKind") == "selection":
                diagnostic = {
                    "turn": turn,
                    "selectionType": response.metadata.get("selectionType"),
                    "outcome": "unique_match" if isinstance(resume.get("selection"), int) else "policy_answered",
                }
                if isinstance(resume.get("selection"), int):
                    diagnostic["choice"] = resume["selection"]
                record["selectionDiagnostics"].append(diagnostic)
            item.update(hitlReply=reply, resume=safe_json(resume),
                        hitlReplyKind=response.metadata.get("pendingKind") or
                        ("approval" if response.status == "awaiting_approval" else response.metadata.get("selectionType", "fields")))
            question = "답변"

    try:
        await asyncio.wait_for(drive(), timeout=config.timeout_seconds)
    except TimeoutError:
        record["runnerError"] = "case_timeout"
    except Exception as exc:
        record["runnerError"] = f"runner_error:{type(exc).__name__}"
    finally:
        journal.close()
        record.update(storedState={"todos": deepcopy(client.todos), "complete": True, "source": "fixture_after_fresh_run"},
                      calls=safe_json(client.calls), backendEvents=safe_json(client.events),
                      actorCalls=observer.actor_calls, modelCalls=observer.model_calls,
                      elapsedSeconds=time.monotonic() - started)
        record["checkpoints"] = [safe_json({"id": item.checkpoint["id"],
                                            "metadata": item.metadata,
                                            "values": item.checkpoint.get("channel_values", {})})
                                 for item in saver.list(None)]
    writes = [event for event in client.events if event["method"] in WRITE_METHODS]
    reads = [event for event in client.events if event["method"] not in WRITE_METHODS]
    generation = [event for event in observer.actor_calls if event["method"] == "goals"]
    states = [checkpoint["values"] for checkpoint in record["checkpoints"]]
    goals = [goal for state in states for goal in state.get("run", {}).get("goals", [])]
    parsed = bool(goals)
    unsupported = any(goal.get("kind") == "unsupported" for goal in goals)
    compiled = any(event.get("type") in {"read_succeeded", "awaiting_approval", "write_attempt"}
                   for state in states for event in state.get("run", {}).get("events", []))
    returned = any(event["status"] == "returned" for event in generation)
    record["milestones"] = {"graphEntered": entered, "generationCalls": len(generation),
                             "generationFailed": any(event["status"] == "error" for event in generation)
                             or (returned and not parsed and not unsupported),
                             "generationReturned": returned, "typedPlanObserved": parsed,
                             "compileObserved": compiled, "unsupportedObserved": unsupported,
                             "firstToolCall": client.events[0]["seq"] if client.events else None,
                             "firstRead": reads[0]["seq"] if reads else None,
                             "firstWrite": writes[0]["seq"] if writes else None}
    known_usage = [event["usage"] for event in observer.model_calls if event["usage"] is not None]
    record["cost"] = {"modelCalls": len(observer.model_calls), "usageMissingCalls": len(observer.model_calls) - len(known_usage),
                       "knownTokens": sum(item["total_tokens"] for item in known_usage) if known_usage else None,
                       "money": None, "source": "provider_callbacks" if observer.model_calls else "injected_actor_only"}
    record["score"] = _score(case, record)
    return safe_json(record)


def _protocol(result, *, official=False, adjudication_ready=False):
    runs = result.get("runs", [])
    repeats = {run.get("repeat", 1) for run in runs}
    expected = {case["id"] for case in result["contract"]["cases"]}
    full60 = len(expected) == 60 and bool(repeats) and all(
        {run["version"] for run in runs if run.get("repeat", 1) == repeat} == {"v3"}
        for repeat in repeats)
    complete = result.get("runState") == "complete" and bool(runs) and all(
        len(run["results"]) == len(expected)
        and {record["caseId"] for record in run["results"]} == expected
        and not any(record.get("runnerError") == "missing_case" for record in run["results"])
        for run in runs)
    unchanged = bool(result.get("codeSnapshotAfter")) and result.get("codeSnapshotBefore") == result["codeSnapshotAfter"]
    blockers = []
    if not full60:
        blockers.append("v3_full60_required")
    if not complete:
        blockers.append("run_incomplete")
    if not unchanged:
        blockers.append("code_changed_or_unverified")
    records = [record for run in runs for record in run["results"]]
    provider_errors = {"RateLimitError", "APIConnectionError", "APITimeoutError", "AuthenticationError"}
    # A complete denominator is not proof of comparable model execution.
    # Keep scores intact; only block an accuracy comparison contaminated by
    # provider failures or runner exceptions whose origin is not established.
    if any(call.get("status") == "error" and call.get("errorType") in provider_errors
           for record in records for boundary in ("actorCalls", "modelCalls")
           for call in record.get(boundary, [])):
        blockers.append("provider_execution_error_observed")
    if any(str(record.get("runnerError") or "").startswith("runner_error:") for record in records):
        blockers.append("unclassified_runner_exception_observed")
    if any(record.get("runnerError") == "hitl_policy_unsupported" for record in records):
        blockers.append("hitl_policy_unsupported_observed")
    if not adjudication_ready:
        blockers.append("adjudication_pending")
    return {"baseline": "v3-only-runtime", "comparison": "current-v3-fresh60",
            "requestedOfficial": official, "executionComplete": complete,
            "adjudicationReady": adjudication_ready,
            "officialComparisonReady": not blockers, "blockers": blockers}


async def _notify(callback, value, **kwargs):
    if callback is not None:
        pending = callback(deepcopy(value), **kwargs)
        if inspect.isawaitable(pending):
            await pending


async def run_suite(contract, *, planner_factory: Callable | None = None,
                    allow_llm=False, versions=("v3",), case_ids=None, repeats=1,
                    config: RunConfig | None = None, official=False, adjudication_ready=False,
                    on_start: Callable | None = None, on_case: Callable | None = None):
    """Fresh runs; callbacks receive snapshots and may be synchronous or async.

    on_start(payload) runs before factories; on_case(record, version=..., repeat=...)
    runs immediately after every completed case. Callback failures stop execution.
    adjudication_ready is supplied only by the caller's validated review adapter.
    """
    config = config or RunConfig()
    validate_contract(contract)
    if tuple(versions) != ("v3",) or repeats < 1:
        raise ValueError("v3-only evaluation requires versions=('v3',) and positive repeats")
    selected = set(case_ids) if case_ids is not None else {case["id"] for case in contract["cases"]}
    if selected - {case["id"] for case in contract["cases"]}:
        raise ValueError("selected case ids are outside contract")
    if official and (len(contract["cases"]) != 60 or len(selected) != 60):
        raise ValueError("official evaluation requires all 60 v3 cases")
    if official and not contract.get("readiness", {}).get("executionReady", contract.get("officialComparisonReady", False)):
        raise ValueError("official comparison requires an execution-ready contract")
    factories = {"v3": planner_factory}
    missing = [version for version in versions if factories[version] is None]
    if missing and not allow_llm:
        raise ValueError("inject factories or explicitly enable --allow-llm")
    result = {"schemaVersion": SCHEMA, "mode": "fresh", "contract": deepcopy(contract),
              "settings": {**asdict(config), "judge": "off", "timezone": "Asia/Seoul",
                           "referenceNow": REFERENCE_NOW.isoformat(),
                           "providerRetries": config.provider_retries},
              "hashes": {"contract": digest(contract), "hitlPolicy": digest([case.get("hitlReplies") for case in contract["cases"]]),
                         "fixture": digest(contract["fixtureSnapshot"]), "settings": digest(asdict(config))},
              "codeSnapshotBefore": code_snapshot(), "runs": [], "runState": "incomplete",
              "plannedRuns": [{"version": version, "repeat": repeat}
                              for repeat in range(1, repeats + 1)
                              for version in (versions if repeat % 2 else tuple(reversed(versions)))]}
    result["protocol"] = _protocol(result, official=official, adjudication_ready=adjudication_ready)
    with phoenix_tracing() as tracer_provider:
        # This guard must cover injected factory construction as well as graph calls.
        with offline_network_guard(not allow_llm):
            await _notify(on_start, result)
            if missing:
                factories["v3"] = paid_factories(config)
            for repeat in range(1, repeats + 1):
                order = versions if repeat % 2 else tuple(reversed(versions))
                for version in order:
                    records = []
                    for case in contract["cases"]:
                        if case["id"] in selected:
                            with evaluation_case_span(
                                tracer_provider,
                                case_id=case["id"],
                                version=version,
                                repeat=repeat,
                                category=case.get("category"),
                            ) as span:
                                record = await _run_case(
                                    case, version, contract, factories[version], config,
                                )
                                record_evaluation_result(span, record)
                        else:
                            record = _missing(case, version)
                        records.append(record)
                        await _notify(on_case, record, version=version, repeat=repeat)
                    result["runs"].append({"version": version, "repeat": repeat,
                                           "results": records, "summary": _summary(records)})
        result["codeSnapshotAfter"] = code_snapshot()
        result["codeChangedDuringRun"] = result["codeSnapshotBefore"] != result["codeSnapshotAfter"]
        result["runState"] = "complete"
        result["protocol"] = _protocol(result, official=official, adjudication_ready=adjudication_ready)
        result["newModelCalls"] = sum(record.get("cost", {}).get("modelCalls", 0)
                                      for run in result["runs"] for record in run["results"])
        return safe_json(result)


class CaseJournal:
    """Exclusive, append-only JSONL evidence. A newline commits each record."""
    def __init__(self, path):
        self.path = Path(path)

    def __enter__(self):
        self.stream = self.path.open("x", encoding="utf-8")
        return self

    def __exit__(self, *exc):
        self.stream.close()

    def _append(self, value):
        self.stream.write(json.dumps(safe_json(value), ensure_ascii=False) + "\n")
        self.stream.flush()
        os.fsync(self.stream.fileno())

    def start(self, payload):
        self._append({"type": "start", "schemaVersion": JOURNAL_SCHEMA, "payload": payload})

    def case(self, record, *, version, repeat):
        self._append({"type": "case", "version": version, "repeat": repeat, "record": record})

    def finish(self, payload):
        self._append({"type": "complete", "codeSnapshotAfter": payload["codeSnapshotAfter"]})


def recover_journal(path, contract=None):
    """Recover committed records without modifying the journal or running graphs."""
    raw = Path(path).read_bytes()
    lines = raw.splitlines(keepends=True)
    truncated = bool(lines and not lines[-1].endswith(b"\n"))
    if truncated:
        lines.pop()  # An interrupted write is not a committed case.
    if not lines:
        raise ValueError("journal has no committed header")
    entries = [json.loads(line) for line in lines]
    header = entries[0]
    if header.get("type") != "start" or header.get("schemaVersion") != JOURNAL_SCHEMA:
        raise ValueError("invalid journal header")
    source = deepcopy(header["payload"])
    if source.get("schemaVersion") != SCHEMA or not source.get("plannedRuns"):
        raise ValueError("invalid journal run plan")
    runs = {}
    for item in source["plannedRuns"]:
        key = (item["version"], item["repeat"])
        if key in runs or key[0] != "v3" or type(key[1]) is not int or key[1] < 1:
            raise ValueError("invalid journal version/repeat")
        runs[key] = {**item, "results": []}
    complete, seen = False, set()
    for entry in entries[1:]:
        if complete:
            raise ValueError("journal contains data after completion")
        if entry.get("type") == "case":
            key = (entry.get("version"), entry.get("repeat"))
            record = entry["record"]
            identity = (*key, record["caseId"])
            if key not in runs or identity in seen or record.get("version") != key[0]:
                raise ValueError("duplicate or invalid journal case")
            seen.add(identity)
            runs[key]["results"].append(record)
        elif entry.get("type") == "complete":
            complete = True
            source["codeSnapshotAfter"] = entry["codeSnapshotAfter"]
        else:
            raise ValueError("unknown journal entry")
    source["runs"] = list(runs.values())
    source["runState"] = "complete" if complete else "incomplete"
    source["codeChangedDuringRun"] = (source["codeSnapshotBefore"] != source["codeSnapshotAfter"]
                                      if complete else None)
    source["recovery"] = {"journalSha256": hashlib.sha256(raw).hexdigest(),
                          "truncatedTail": truncated, "completedRecords": len(seen)}
    return rescore(source, contract)


def rescore(source, contract=None):
    """Pure saved-evidence scoring; no fixture, graph, planner or model execution."""
    if source.get("schemaVersion") != SCHEMA:
        raise ValueError("use the existing T21 rescorer for legacy artifacts")
    contract = deepcopy(contract if contract is not None else source["contract"])
    original = {case["id"]: case["query"] for case in source["contract"]["cases"]}
    cases = {case["id"]: case for case in contract["cases"]}
    if len(cases) != len(contract["cases"]) or {key: case["query"] for key, case in cases.items()} != original:
        raise ValueError("rescore contract ids/query differ from recorded source")
    for key in ("referenceNow", "timezone", "fixtureProfile", "fixtureSnapshot"):
        if contract.get(key) != source["contract"].get(key):
            raise ValueError(f"rescore {key} differs from recorded source")
    result = deepcopy(source)
    result.update(mode="same-trace-rescore", newModelCalls=0, contract=contract,
                  rescoreProvenance={"sourceContract": digest(source["contract"]), "scoringContract": digest(contract),
                                     "scorerSha256": hashlib.sha256((AGENT_DIR / "scripts/outcome_evaluator.py").read_bytes()).hexdigest()})
    for run in result["runs"]:
        records = {record["caseId"]: record for record in run["results"]}
        if len(records) != len(run["results"]) or set(records) - set(cases):
            raise ValueError("duplicate or unknown saved case ids")
        run["results"] = []
        for case_id, case in cases.items():
            record = records.get(case_id) or _missing(case, run["version"])
            if record.get("question") != case["query"]:
                raise ValueError(f"saved query changed: {case_id}")
            record["originalRecordedScore"] = deepcopy(record.get("originalRecordedScore", record.get("score")))
            record["score"] = _score(case, record)
            run["results"].append(record)
        run["summary"] = _summary(run["results"])
    result["protocol"] = _protocol(result, official=source.get("protocol", {}).get("requestedOfficial", False))
    return result


def adjudicate(source, review):
    """Apply attributed semantic decisions, without rerunning automatic scoring."""
    from evaluation_manual_review import apply_manual_review
    result = apply_manual_review(source, review)
    pending = False
    for run in result['runs']:
        for record in run['results']:
            # A proven automatic failure is already final; review cannot waive it.
            if record['automaticScore']['verdict'] == 'fail':
                continue
            reviewed = {item['criterionId'] for item in record['manualDecisions']}
            pending |= any(marker.removeprefix('manual_review:') not in reviewed
                           for marker in record['automaticScore']['unverifiable']
                           if marker.startswith('manual_review:'))
    result['protocol'] = _protocol(result,
        official=source.get('protocol', {}).get('requestedOfficial', False), adjudication_ready=not pending)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("dry", "run", "rescore", "recover", "export-review", "apply-review"), default="dry")
    parser.add_argument("--manifest", type=Path, help="defaults to saved contract for recovery/rescore")
    parser.add_argument("--allow-llm", action="store_true")
    parser.add_argument("--official", action="store_true")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--review", type=Path, help="hash-bound blinded semantic decisions")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--journal", type=Path, help="run journal; default: <output>.journal.jsonl")
    parser.add_argument("--cases", help="comma-separated IDs; omitted cases remain in denominator")
    parser.add_argument("--versions", nargs="+", choices=("v3",), default=["v3"])
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--model", default="gpt-5.6-luna")
    parser.add_argument("--reasoning-effort", choices=("none", "low", "medium", "high", "xhigh", "max"), default="none")
    parser.add_argument("--max-turns", type=int, default=8)
    parser.add_argument("--max-model-calls", type=int, default=32)
    parser.add_argument("--timeout-seconds", type=float, default=180)
    parser.add_argument("--provider-retries", type=int, default=3)
    parser.add_argument("--provider-backoff-seconds", type=float, default=15)
    parser.add_argument("--provider-min-interval-seconds", type=float, default=1)
    args = parser.parse_args(argv)
    if args.mode == "run" and not args.allow_llm:
        parser.error("--mode run requires explicit --allow-llm")
    if args.mode != "dry" and args.output is None:
        parser.error("--output is required; existing artifacts are never overwritten")
    if args.output and (args.output.exists() or args.output.is_symlink()):
        parser.error("output already exists; select a new artifact path")
    if args.output and (not args.output.parent.is_dir() or not os.access(args.output.parent, os.W_OK)):
        parser.error("output parent directory must exist and be writable before a run")
    if args.mode in {"rescore", "recover", "export-review", "apply-review"} and args.source is None:
        parser.error("offline evidence modes require --source")
    if args.mode == 'apply-review' and args.review is None:
        parser.error('--mode apply-review requires --review')
    if args.mode in {'export-review', 'apply-review'} and args.manifest is not None:
        parser.error('manual review uses the frozen source contract; rescore separately first')
    journal_path = args.journal or (Path(str(args.output) + ".journal.jsonl") if args.output else None)
    if args.mode == "run" and (journal_path.exists() or journal_path.is_symlink() or journal_path == args.output):
        parser.error("journal already exists or equals output; select a new artifact path")
    try:
        contract = json.loads(args.manifest.read_text(encoding="utf-8")) if args.manifest else None
        if args.mode == 'export-review':
            from evaluation_manual_review import export_blinded_cases
            payload = export_blinded_cases(json.loads(args.source.read_text(encoding='utf-8')))
        elif args.mode == 'apply-review':
            payload = adjudicate(json.loads(args.source.read_text(encoding='utf-8')),
                                 json.loads(args.review.read_text(encoding='utf-8')))
        elif args.mode == "recover":
            payload = recover_journal(args.source, contract)
        elif args.mode == "rescore":
            payload = rescore(json.loads(args.source.read_text(encoding="utf-8")), contract)
        else:
            contract = contract or json.loads(DEFAULT_MANIFEST.read_text(encoding="utf-8"))
            validate_contract(contract)
            if args.mode == "dry":
                payload = {"mode": "dry", "total": len(contract["cases"]), "newModelCalls": 0,
                           "officialComparisonReady": False,
                            "baseline": "v3-only-runtime",
                            "blockers": ["v3_full60_required", "adjudication_pending", *contract.get("blockers", [])],
                           "referenceNow": REFERENCE_NOW.isoformat(), "fixtureProfile": contract["fixtureProfile"],
                           "contractSha256": digest(contract)}
            else:
                config = RunConfig(
                    args.model,
                    args.reasoning_effort,
                    args.max_turns,
                    args.max_model_calls,
                    args.timeout_seconds,
                    args.provider_retries,
                    args.provider_backoff_seconds,
                    args.provider_min_interval_seconds,
                )
                # Reserve both files before any model construction. On interruption
                # the output stays empty; the journal preserves committed cases.
                with CaseJournal(journal_path) as journal, args.output.open("x", encoding="utf-8") as stream:
                    payload = asyncio.run(run_suite(contract, allow_llm=True, versions=tuple(args.versions),
                                                    case_ids=set(args.cases.split(",")) if args.cases else None,
                                                    repeats=args.repeats, config=config, official=args.official,
                                                    on_start=journal.start, on_case=journal.case))
                    journal.finish(payload)
                    json.dump(safe_json(payload), stream, ensure_ascii=False, indent=2)
                    stream.write("\n")
                    stream.flush()
                    os.fsync(stream.fileno())
        if args.output and args.mode != "run":
            with args.output.open("x", encoding="utf-8") as stream:
                json.dump(safe_json(payload), stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
        if args.output:
            print(json.dumps({"output": str(args.output), "newModelCalls": payload.get("newModelCalls", 0)}, ensure_ascii=False))
        else:
            print(json.dumps(safe_json(payload), ensure_ascii=False, indent=2))
    except (ValueError, OSError) as exc:
        # No provider exception bodies, settings or credentials on stdout/stderr.
        parser.error(f"{type(exc).__name__}: check input contract, fixture and output path")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
