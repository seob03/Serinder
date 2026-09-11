#!/usr/bin/env python3
"""실제 Agent HTTP → Java API → PostgreSQL 경계를 통과하는 60회 평가.

기존 fixture 평가와 달리 격리 계정의 실제 Java API에 Todo를 다시 시드하고,
각 질의를 Agent API로 실행한 뒤 Java 조회 결과를 golden fact와 비교한다.
공지 케이스는 테스트 계정에 시드한 최소 공지 세트를 사용한다.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

AGENT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = AGENT_DIR / "src"
if str(AGENT_DIR / "scripts") not in sys.path:
    sys.path.insert(0, str(AGENT_DIR / "scripts"))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from evaluate_fixture_e2e import FIXTURE_CASES, FixtureCase  # noqa: E402


LOGGER = logging.getLogger("live-backend-e2e")
SEOUL = "+09:00"
REFERENCE_WEEK_START = "2026-09-07"
REFERENCE_WEEK_END = "2026-09-13"
KST = ZoneInfo("Asia/Seoul")
UTC = ZoneInfo("UTC")


def _cookie_parts(path: Path) -> tuple[str, str]:
    """Netscape cookie jar를 API Cookie 헤더와 CSRF 토큰으로 변환한다."""

    pairs: list[str] = []
    csrf = ""
    for line in path.read_text().splitlines():
        if not line or (line.startswith("#") and not line.startswith("#HttpOnly_")):
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        fields = line.split("\t")
        if len(fields) < 7:
            continue
        name, value = fields[5], fields[6]
        if name in {"JSESSIONID", "XSRF-TOKEN"}:
            pairs.append(f"{name}={value}")
        if name == "XSRF-TOKEN":
            csrf = value.replace("%2B", "+")
    return "; ".join(pairs), csrf


class JavaApi:
    """격리 테스트 계정으로 실제 Java Todo API를 호출하는 작은 harness."""

    def __init__(self, base_url: str, cookie_file: Path) -> None:
        self.base_url = base_url.rstrip("/")
        self.cookie, self.csrf = _cookie_parts(cookie_file)
        self.client = httpx.AsyncClient(timeout=30.0)

    async def close(self) -> None:
        await self.client.aclose()

    async def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        headers = {"Cookie": self.cookie}
        if method.upper() in {"POST", "PATCH", "PUT", "DELETE"}:
            headers["X-XSRF-TOKEN"] = self.csrf
        response = await self.client.request(
            method,
            f"{self.base_url}{path}",
            headers=headers,
            json=payload,
        )
        if response.status_code >= 400:
            raise RuntimeError(f"java {method} {path} {response.status_code}: {response.text[:400]}")
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def todos(self) -> list[dict[str, Any]]:
        result = await self.request("GET", "/api/todos/all")
        return result if isinstance(result, list) else []

    async def clear_todos(self) -> None:
        for item in await self.todos():
            item_id = item.get("id")
            if item_id:
                await self.request("DELETE", f"/api/todos/{item_id}")

    async def create(self, title: str, subject: str, due: str, *, completed: bool = False) -> dict[str, Any]:
        item = await self.request(
            "POST",
            "/api/todos",
            {
                "title": title,
                "subject": subject,
                "dueAt": f"{due}T23:59:59{SEOUL}",
                "endsAt": f"{due}T23:59:59{SEOUL}",
                "allDay": True,
                "color": "#3366FF",
                "important": False,
                "completed": completed,
            },
        )
        if completed and not item.get("completed"):
            item = await self.update(str(item["id"]), {"completed": True})
        return item

    async def update(self, item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self.request("PATCH", f"/api/todos/{item_id}", payload)

    async def place(self, item_id: str, scheduled_date: str | None) -> dict[str, Any]:
        return await self.request(
            "PATCH",
            f"/api/calendar-items/PERSONAL_TODO/{item_id}/placement",
            {"scheduledDate": scheduled_date, "folderId": None, "displayOrder": 0},
        )

    async def schedule(self, item_id: str, start_utc: str, end_utc: str) -> dict[str, Any]:
        return await self.request(
            "PATCH",
            f"/api/calendar-items/PERSONAL_TODO/{item_id}/schedule",
            {"plannedStartAt": start_utc, "plannedEndAt": end_utc},
        )


async def seed_base(java: JavaApi) -> dict[str, str]:
    """각 케이스 시작 전에 동일한 5개 Todo 상태를 복원한다."""

    await java.clear_todos()
    ids: dict[str, str] = {}
    ids["todo-os"] = str((await java.create("운영체제 과제", "운영체제", "2026-09-09"))["id"])
    ids["todo-review"] = str((await java.create("과제 복습", "운영체제", "2026-09-10"))["id"])
    ids["todo-review-2"] = str((await java.create("과제 복습", "자료구조", "2026-09-12"))["id"])
    ids["todo-meeting"] = str((await java.create("회의 준비", "개인", "2026-09-11"))["id"])
    ids["todo-review-done"] = str((await java.create("과제 복습 완료", "운영체제", "2026-09-05", completed=True))["id"])

    await java.place(ids["todo-os"], "2026-09-09")
    await java.schedule(ids["todo-os"], "2026-09-09T01:00:00Z", "2026-09-09T02:00:00Z")
    # Resize/move scenarios explicitly target a Todo that is already on the
    # timetable; keep its due-date anchors separate from this planned range.
    await java.place(ids["todo-review"], "2026-09-10")
    await java.schedule(ids["todo-review"], "2026-09-10T01:00:00Z", "2026-09-10T02:00:00Z")
    await java.place(ids["todo-meeting"], "2026-09-11")
    await java.schedule(ids["todo-meeting"], "2026-09-11T06:00:00Z", "2026-09-11T07:00:00Z")
    for key in ("todo-review-2", "todo-review-done"):
        await java.place(ids[key], None)
    return ids


def _date_values(query: str) -> tuple[str, str]:
    """평가용 HITL 날짜 기본값. 명시 날짜가 없으면 이번 주를 사용한다."""

    matches = re.findall(r"(\d{1,2})월\s*(\d{1,2})일", query)
    if len(matches) >= 2:
        start = f"2026-{int(matches[0][0]):02d}-{int(matches[0][1]):02d}"
        end = f"2026-{int(matches[1][0]):02d}-{int(matches[1][1]):02d}"
        return start, end
    return REFERENCE_WEEK_START, REFERENCE_WEEK_END


def _natural_reply(case: FixtureCase, fields: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """inputSchema를 보고 평가용 자연어와 구조화 resume을 함께 만든다."""

    values: dict[str, Any] = {}
    for field in fields:
        name = str(field.get("name") or "")
        if name == "from":
            values[name] = _date_values(case.query)[0]
        elif name == "to":
            values[name] = _date_values(case.query)[1]
        elif name in {"period", "range"}:
            values[name] = "this_week"
        elif name in {"duration", "minutes"}:
            found = re.search(r"(\d+)\s*분", case.query)
            values[name] = int(found.group(1)) if found else 60
        elif name in {"start", "startTime", "time"}:
            if "오후 8시" in case.query:
                values[name] = "20:00"
            elif "오후 11시 30분" in case.query:
                values[name] = "23:30"
            else:
                values[name] = "10:00"
        elif name in {"title", "todoTitle"}:
            values[name] = str(case.expected_post.get("title") or "회의 준비")
        elif name in {"query", "searchQuery"}:
            values[name] = "폭력예방교육"
        elif name in {"noticeId", "notice_id"}:
            values[name] = "notice-svp"
        elif name in {"changes", "change", "update"}:
            values[name] = "날짜를 9월 11일로 바꿔줘"
        elif name in {"subject", "courseName"}:
            values[name] = "운영체제"
        else:
            values[name] = "이번 주"
    if not values:
        values = {"period": "this_week"}
    if "from" in values and "to" in values:
        text = f"{values['from']}부터 {values['to']}까지"
    elif "duration" in values:
        text = f"{values['duration']}분"
    elif "changes" in values:
        text = str(values["changes"])
    elif "query" in values:
        text = str(values["query"])
    else:
        text = "이번 주"
    return text, values


async def drive_case(
    case: FixtureCase,
    *,
    agent: httpx.AsyncClient,
    java: JavaApi,
    cookie: str,
    ids: dict[str, str],
    run: int,
) -> dict[str, Any]:
    """한 질의를 HITL 승인까지 끝까지 구동한다."""

    thread_id = f"live60-{run}-{case.case_id}-{uuid.uuid4().hex[:8]}"
    question = case.query
    resume: dict[str, Any] | None = None
    steps: list[dict[str, Any]] = []
    final: dict[str, Any] = {}
    for step in range(8):
        payload: dict[str, Any] = {"question": question, "threadId": thread_id}
        if resume is not None:
            payload["resume"] = resume
        response = await agent.post(
            "/v1/agent/query",
            headers={"Cookie": cookie},
            json=payload,
        )
        response.raise_for_status()
        final = response.json()
        metadata = final.get("metadata") or {}
        steps.append(
            {
                "step": step,
                "status": final.get("status"),
                "intent": final.get("intent"),
                "missingFields": metadata.get("missingFields", []),
                "toolCalls": metadata.get("toolCalls", []),
            }
        )
        if final.get("status") == "completed" or final.get("status") == "error":
            break
        if (
            case.expected_status
            and final.get("status") == case.expected_status
            and set(case.expected_missing_fields).issubset(
                set(metadata.get("missingFields") or [])
            )
        ):
            # A supported safety rejection is a terminal E2E outcome. Do not
            # keep resubmitting the same invalid duration and create noise.
            break
        if final.get("status") == "awaiting_approval":
            question, resume = "승인", {"approved": True}
            continue
        if final.get("status") == "needs_input":
            if metadata.get("selectionType") in {"todo", "notice"}:
                options = metadata.get("candidateOptions") or []
                choice = 1
                target_key = str(case.expected_post.get("id") or "")
                target_title = {
                    "todo-os": "운영체제 과제",
                    "todo-review": "과제 복습",
                    "todo-meeting": "회의 준비",
                }.get(target_key)
                target_subject = {"todo-review": "운영체제"}.get(target_key)
                if metadata.get("selectionType") == "notice" and case.expected_notice_id:
                    notice_titles = {
                        "notice-svp": "폭력예방교육",
                        "notice-enroll": "수강신청",
                        "notice-scholarship": "장학금",
                    }
                    target_title = notice_titles.get(case.expected_notice_id)
                if target_title and options:
                    for option in options:
                        haystack = " ".join(str(option.get(key) or "") for key in ("title", "subject", "courseName"))
                        if target_title in haystack and (not target_subject or target_subject in haystack):
                            choice = int(option.get("choice") or 1)
                            break
                question, resume = f"{choice}번", {"selection": f"{choice}번"}
                continue
            schema = metadata.get("inputSchema") or {}
            question, resume = _natural_reply(case, schema.get("fields", []))
            continue
        break
    observed = await java.todos()
    return {"response": final, "steps": steps, "todos": observed, "threadId": thread_id}


def _title(item: dict[str, Any]) -> tuple[str, str]:
    return str(item.get("title") or ""), str(item.get("courseName") or item.get("subject") or "")


def _find_todo(todos: list[dict[str, Any]], title: str, subject: str | None = None) -> dict[str, Any] | None:
    matches = [item for item in todos if str(item.get("title")) == title]
    if subject:
        matches = [item for item in matches if str(item.get("courseName") or item.get("subject") or "") == subject]
    return matches[0] if matches else None


def _expected_post(case: FixtureCase) -> dict[str, Any]:
    """상대 날짜 케이스는 실행일 기준으로 기대값을 계산한다."""

    expected = dict(case.expected_post or {})
    tomorrow = datetime.now(KST).date() + timedelta(days=1)
    if case.case_id == "E22":
        expected["date"] = tomorrow.isoformat()
    elif case.case_id == "E26":
        expected["startsAt"] = f"{tomorrow.isoformat()}T10:00"
    return expected


def evaluate(case: FixtureCase, result: dict[str, Any], ids: dict[str, str]) -> tuple[bool, list[str], dict[str, Any]]:
    response = result["response"]
    todos = result["todos"]
    failures: list[str] = []
    observed: dict[str, Any] = {
        "status": response.get("status"),
        "intent": response.get("intent"),
        "toolCalls": (response.get("metadata") or {}).get("toolCalls", []),
        "answer": response.get("answer"),
    }
    if case.expected_status:
        if response.get("status") != case.expected_status:
            failures.append(f"status:{response.get('status')}!={case.expected_status}")
        missing_fields = set((response.get("metadata") or {}).get("missingFields") or [])
        for field in case.expected_missing_fields:
            if field not in missing_fields:
                failures.append(f"missing_field:{field}")
        observed["expectedSafeRejection"] = not failures
        return not failures, failures, observed
    if case.kind == "unsupported":
        passed = response.get("intent") == "unsupported" or response.get("status") == "error"
        return passed, [] if passed else ["unsupported_not_blocked"], observed
    if response.get("status") != "completed":
        failures.append(f"status:{response.get('status')}")
    if response.get("intent") != case.expected_intent:
        failures.append(f"intent:{response.get('intent')}!={case.expected_intent}")
    data = response.get("data") or {}
    calls = set(observed["toolCalls"])
    for mutation in (data.get("mutations") if isinstance(data, dict) else []) or []:
        if isinstance(mutation, dict) and mutation.get("tool"):
            calls.add(str(mutation["tool"]))
    if isinstance(data, dict):
        for key in ("scheduled", "library", "deadlineSummary", "scheduleAnalysis"):
            if key in data:
                calls.add("planner_query")
        if "scheduleMutation" in data:
            calls.add("schedule_mutation")
    observed["toolCalls"] = sorted(calls)
    if case.expected_tools and not set(case.expected_tools).issubset(calls):
        failures.append(f"tools_missing:{sorted(set(case.expected_tools) - calls)}")

    if case.kind in {"planner", "composite"}:
        items = []
        if isinstance(data.get("scheduled"), list):
            items.extend(data["scheduled"])
        if isinstance(data.get("library"), list):
            items.extend(data["library"])
        if isinstance(data.get("planner"), dict):
            items.extend(data["planner"].get("scheduled", []))
            items.extend(data["planner"].get("library", []))
        titles = {_title(item) for item in items if isinstance(item, dict)}
        observed["items"] = sorted(titles)
        required = {
            "todo-os": ("운영체제 과제", "운영체제"),
            "todo-review": ("과제 복습", "운영체제"),
            "todo-review-2": ("과제 복습", "자료구조"),
            "todo-meeting": ("회의 준비", "개인"),
        }
        missing = [symbol for symbol in case.expected_ids if required.get(symbol) not in titles]
        if missing:
            failures.append(f"items_missing:{missing}")
    if case.kind == "notice_list":
        actual = {str(item.get("id")) for item in data.get("notices", [])}
        observed["noticeIds"] = sorted(actual)
        if actual != set(case.expected_ids):
            failures.append(f"notice_ids:{sorted(actual)}")
    if case.kind == "notice_search":
        actual = {str(item.get("id")) for item in data.get("notices", [])}
        observed["noticeIds"] = sorted(actual)
        if not set(case.expected_ids).issubset(actual):
            failures.append(f"notice_search_missing:{sorted(set(case.expected_ids)-actual)}")
    if case.kind == "notice_detail":
        detail = data.get("notice") if isinstance(data, dict) else None
        actual = str((detail or {}).get("id"))
        observed["noticeId"] = actual
        if actual != case.expected_notice_id:
            failures.append(f"notice_detail:{actual}!={case.expected_notice_id}")
    if case.kind == "deadline":
        summary = data.get("deadlineSummary") or {}
        deadlines = summary.get("deadlines", []) if isinstance(summary, dict) else []
        observed["deadlineCount"] = len(deadlines)
        expected_titles = {"운영체제 과제", "과제 복습", "회의 준비"}
        if not any(str(item.get("title")) in expected_titles for item in deadlines if isinstance(item, dict)):
            failures.append("deadline_facts_missing")
    if case.kind == "analysis" and not isinstance(data.get("scheduleAnalysis"), dict):
        failures.append("schedule_analysis_missing")

    expected = _expected_post(case)
    if expected:
        target_id = ids.get(str(expected.get("id"))) if expected.get("id") else None
        if expected.get("deleted"):
            deleted_id = ids.get(str(expected["deleted"]))
            found = any(str(item.get("id")) == deleted_id for item in todos)
            observed["deletedStillExists"] = found
            if found:
                failures.append("delete_not_persisted")
        else:
            target = next((item for item in todos if target_id and str(item.get("id")) == target_id), None)
            if target is None and expected.get("title"):
                candidates = [item for item in todos if str(item.get("title")) == str(expected["title"])]
                if expected.get("date"):
                    candidates = [item for item in candidates if str(item.get("scheduledDate") or "") == str(expected["date"])] or candidates
                target = candidates[-1] if candidates else None
            observed["postItem"] = target
            if target is None:
                failures.append("mutation_target_missing")
            else:
                if expected.get("title") and target.get("title") != expected["title"]:
                    failures.append("title_not_persisted")
                if expected.get("dueAt"):
                    expected_due = datetime.fromisoformat(str(expected["dueAt"]) + "T00:00:00+09:00")
                    expected_due_utc = expected_due.astimezone(UTC).isoformat().replace("+00:00", "Z")
                    actual_due = str(target.get("startsAt") or "")
                    if not actual_due.startswith(expected_due_utc[:16]):
                        failures.append("date_not_persisted")
                if expected.get("date"):
                    date = str(target.get("scheduledDate") or target.get("startsAt") or "")
                    if str(expected["date"]) not in date:
                        failures.append("create_date_not_persisted")
                if expected.get("startsAt"):
                    start = str(target.get("plannedStartAt") or target.get("startsAt") or "")
                    expected_start = datetime.fromisoformat(str(expected["startsAt"]) + ":00" if len(str(expected["startsAt"])) == 16 else str(expected["startsAt"]) + "+09:00")
                    expected_start_utc = expected_start.replace(tzinfo=KST).astimezone(UTC).isoformat().replace("+00:00", "Z")
                    if expected_start_utc[:16] not in start and str(expected["startsAt"]) not in start:
                        failures.append("start_not_persisted")
                if expected.get("duration"):
                    start = target.get("plannedStartAt")
                    end = target.get("plannedEndAt")
                    if not start or not end:
                        failures.append("duration_schedule_missing")
                    else:
                        duration = (datetime.fromisoformat(str(end).replace("Z", "+00:00")) - datetime.fromisoformat(str(start).replace("Z", "+00:00"))).total_seconds() / 60
                        if int(duration) != int(expected["duration"]):
                            failures.append(f"duration:{int(duration)}!={expected['duration']}")
    return not failures, failures, observed


async def run(args: argparse.Namespace) -> int:
    cookie_file = Path(args.cookie_file)
    cookie, _ = _cookie_parts(cookie_file)
    java = JavaApi(args.java_url, cookie_file)
    agent = httpx.AsyncClient(base_url=args.agent_url.rstrip("/"), timeout=180.0)
    all_results: list[dict[str, Any]] = []
    requested = set(args.case or [])
    cases = tuple(case for case in FIXTURE_CASES if not requested or case.case_id in requested)
    if not cases:
        raise SystemExit("--case에 해당하는 fixture 케이스가 없습니다.")
    try:
        for run_number in range(1, args.repeat + 1):
            for case in cases:
                ids = await seed_base(java)
                LOGGER.info("live-case stage=start run=%s case=%s question=%s", run_number, case.case_id, case.query)
                result = await drive_case(case, agent=agent, java=java, cookie=cookie, ids=ids, run=run_number)
                passed, failures, observed = evaluate(case, result, ids)
                entry = {
                    "caseId": case.case_id,
                    "run": run_number,
                    "question": case.query,
                    "passed": passed,
                    "failures": failures,
                    "observed": observed,
                    "steps": result["steps"],
                }
                all_results.append(entry)
                LOGGER.info("live-case stage=end run=%s case=%s result=%s failures=%s", run_number, case.case_id, "passed" if passed else "failed", failures)
        await java.clear_todos()
    finally:
        await agent.aclose()
        await java.close()

    total = len(all_results)
    passed = sum(1 for item in all_results if item["passed"])
    mutation = [item for item in all_results if int(item["caseId"][1:]) >= 16 and item["caseId"] != "E29"]
    mutation_passed = sum(1 for item in mutation if item["passed"])
    payload = {
        "suite": "LIVE-BACKEND-E2E-60",
        "agentUrl": args.agent_url,
        "javaUrl": args.java_url,
        "referenceWeek": {"from": REFERENCE_WEEK_START, "to": REFERENCE_WEEK_END},
        "cases": len(cases),
        "repeat": args.repeat,
        "totalRuns": total,
        "passed": passed,
        "successRate": round(passed / total * 100, 1) if total else 0,
        "mutationRuns": len(mutation),
        "mutationPassed": mutation_passed,
        "mutationSuccessRate": round(mutation_passed / len(mutation) * 100, 1) if mutation else 0,
        "verification": "각 케이스 직후 Java GET /api/todos/all 재조회",
        "results": all_results,
    }
    json_path = Path(args.json_out)
    md_path = Path(args.markdown_out)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    lines = [
        "# LIVE-BACKEND-E2E-60 Agent 평가",
        "",
        "- 실제 Agent API → Java Spring API → 로컬 PostgreSQL 경계 실행",
        "- 격리 테스트 계정과 목업 공지 3건 사용",
        "- 각 케이스 시작 전에 동일한 5개 Todo를 Java API로 재시드",
        "- 각 케이스 종료 직후 `GET /api/todos/all`로 저장 상태 재검증",
        "",
        "## 결과",
        "",
        f"- 전체: **{passed}/{total} ({payload['successRate']}%)**",
        f"- mutation 저장 후조건: **{mutation_passed}/{len(mutation)} ({payload['mutationSuccessRate']}%)**",
        "",
        "## 케이스별 결과",
        "",
        "| 케이스 | 실행 | 결과 | 실패 원인 |",
        "|---|---:|---|---|",
    ]
    for item in all_results:
        lines.append(f"| {item['caseId']} | {item['run']} | {'PASS' if item['passed'] else 'FAIL'} | {'; '.join(item['failures']) or '-'} |")
    lines.extend(["", "## 해석", "", "이 결과는 라우터 계약만 보는 fixture 평가가 아니라 실제 HTTP·인증·Java 저장 경계를 포함한다. 단, 공지 데이터는 eCampus 원문 대신 격리 계정 목업 공지다."])
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(lines) + "\n")
    print(f"LIVE-BACKEND-E2E-60: {passed}/{total} ({payload['successRate']}%)")
    print(f"mutation-postcondition: {mutation_passed}/{len(mutation)} ({payload['mutationSuccessRate']}%)")
    print(f"json={json_path}")
    print(f"markdown={md_path}")
    return 0 if passed == total else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent-url", default="http://127.0.0.1:8200")
    parser.add_argument("--java-url", default="http://127.0.0.1:8081")
    parser.add_argument("--cookie-file", default="/tmp/serinder-live60-cookie.txt")
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--json-out", default=str(AGENT_DIR / "evaluations/live-backend-60-results.json"))
    parser.add_argument("--markdown-out", default=str(AGENT_DIR / "evaluations/live-backend-60-report.md"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
