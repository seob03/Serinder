"""조회 결과의 근거를 싸게 검증하는 Evidence-CRAG 보조 모듈.

여기서는 답변을 생성하지 않는다. 공지에 식별자·제목이 있는지, planner 결과에
예상 collection이 있는지처럼 결과 형태와 최소 근거만 확인해 그래프가 신뢰도
메타데이터를 붙일 수 있게 한다.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class EvidenceItem(BaseModel):
    """인증 정보 없이 저장된 원문을 가리키는 안전한 근거 항목."""

    id: str
    title: str
    source_url: str | None = None
    course_name: str | None = None
    tool: str


class EvidenceDecision(BaseModel):
    """답변 신뢰도를 제한하는 Evidence-CRAG 판정."""

    status: Literal["correct", "ambiguous", "incorrect"]
    evidence: list[EvidenceItem] = Field(default_factory=list)
    reason: str | None = None


def verify_notice_result(data: Any, query: str | None = None) -> EvidenceDecision:
    """안정적인 식별자와 제목이 있는 공지 후보만 근거로 인정한다."""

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
    """성공한 read 도구별로 결정론적 근거 검증을 실행한다."""

    decisions: dict[str, EvidenceDecision] = {}
    for tool, data in results.items():
        if tool in {"academic_list", "academic_search", "academic_detail"}:
            decisions[tool] = verify_notice_result(data)
        elif tool == "planner_query":
            decisions[tool] = _verify_planner_result(data)
    return decisions


def _notice_candidates(data: Any) -> list[dict[str, Any]]:
    """목록 응답과 단일 상세 응답을 공통 후보 목록으로 펼친다."""

    if isinstance(data, dict) and isinstance(data.get("notices"), list):
        return [item for item in data["notices"] if isinstance(item, dict)]
    if isinstance(data, dict) and data.get("id"):
        return [data]
    return []


def _verify_planner_result(data: Any) -> EvidenceDecision:
    """planner 응답이 scheduled/library 두 collection을 갖는지 확인한다."""

    if not isinstance(data, dict):
        return EvidenceDecision(status="incorrect", reason="일정 결과가 객체가 아닙니다.")
    if not isinstance(data.get("scheduled"), list) or not isinstance(data.get("library"), list):
        return EvidenceDecision(status="incorrect", reason="일정 결과에 scheduled/library가 없습니다.")
    return EvidenceDecision(status="correct")


def _safe_url(value: Any) -> str | None:
    """외부 링크는 HTTP(S)만 근거 URL로 보존한다."""

    text = str(value or "").strip()
    return text if text.startswith(("https://", "http://")) else None
