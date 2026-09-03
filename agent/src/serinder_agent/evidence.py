"""Deterministic evidence checks for notice and planner tool outputs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class EvidenceItem(BaseModel):
    """A safe reference to persisted source data, never an auth credential."""

    id: str
    title: str
    source_url: str | None = None
    course_name: str | None = None
    tool: str


class EvidenceDecision(BaseModel):
    """Evidence-CRAG result used to gate answer confidence."""

    status: Literal["correct", "ambiguous", "incorrect"]
    evidence: list[EvidenceItem] = Field(default_factory=list)
    reason: str | None = None


def verify_notice_result(data: Any, query: str | None = None) -> EvidenceDecision:
    """Accept only notice candidates with stable identity and a useful title."""

    notices = _notice_candidates(data)
    if not notices:
        return EvidenceDecision(status="ambiguous", reason="공지 후보가 없습니다.")
    evidence: list[EvidenceItem] = []
    for notice in notices:
        identifier = str(notice.get("id") or notice.get("externalId") or "").strip()
        title = str(notice.get("title") or "").strip()
        if not identifier or not title:
            continue
        evidence.append(EvidenceItem(
            id=identifier,
            title=title,
            source_url=_safe_url(notice.get("sourceUrl")),
            course_name=str(notice.get("courseName") or "").strip() or None,
            tool="notice",
        ))
    if not evidence:
        return EvidenceDecision(status="incorrect", reason="공지 식별자·제목이 없는 결과입니다.")
    if query:
        tokens = [token.casefold() for token in query.split() if token.strip()]
        searchable = " ".join(item.title for item in evidence).casefold()
        if tokens and not all(token in searchable for token in tokens):
            return EvidenceDecision(
                status="ambiguous",
                evidence=evidence,
                reason="검색어와 후보 근거가 완전히 일치하지 않습니다.",
            )
    return EvidenceDecision(status="correct", evidence=evidence)


def verify_read_results(results: dict[str, Any]) -> dict[str, EvidenceDecision]:
    """Run a cheap deterministic verifier for each successful read tool."""

    decisions: dict[str, EvidenceDecision] = {}
    for tool, data in results.items():
        if tool in {"academic_list", "academic_search", "academic_detail"}:
            decisions[tool] = verify_notice_result(data)
        elif tool == "planner_query":
            decisions[tool] = _verify_planner_result(data)
    return decisions


def _notice_candidates(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, dict) and isinstance(data.get("notices"), list):
        return [item for item in data["notices"] if isinstance(item, dict)]
    if isinstance(data, dict) and data.get("id"):
        return [data]
    return []


def _verify_planner_result(data: Any) -> EvidenceDecision:
    if not isinstance(data, dict):
        return EvidenceDecision(status="incorrect", reason="일정 결과가 객체가 아닙니다.")
    if not isinstance(data.get("scheduled"), list) or not isinstance(data.get("library"), list):
        return EvidenceDecision(status="incorrect", reason="일정 결과에 scheduled/library가 없습니다.")
    return EvidenceDecision(status="correct")


def _safe_url(value: Any) -> str | None:
    text = str(value or "").strip()
    return text if text.startswith(("https://", "http://")) else None
