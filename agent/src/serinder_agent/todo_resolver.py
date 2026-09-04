"""수정·삭제 전에 Todo 대상을 찾는 결정론적 resolver.

LLM에게 내부 ID를 만들게 하지 않고 인증된 사용자 Todo 목록에서 제목·과목·
날짜의 lexical 유사도를 계산한다. 최종 선택은 그래프의 HITL 단계가 번호
목록으로 사용자에게 확인받는다.
"""

from __future__ import annotations

from difflib import SequenceMatcher
import re
import unicodedata
from typing import Any, Iterable


_TOKEN_PATTERN = re.compile(r"[\w가-힣]+", re.UNICODE)
_VAGUE_COUNT_PATTERN = re.compile(
    r"(?:\s+|^)(?:하나|한\s*개|한\s*건|한건|한\s*개만|하나만)(?=\s|$)",
    re.IGNORECASE,
)
_ACTION_PATTERN = re.compile(
    r"(?:삭제|지워|제거|수정|변경|바꿔|바꾸|옮겨|이동|해줘|해주세요|할래|줘)$",
    re.IGNORECASE,
)


def normalize_text(value: Any) -> str:
    """비교 전에 공백·문장부호·Unicode 표기를 같은 형태로 정리한다."""

    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return "".join(_TOKEN_PATTERN.findall(text))


def tokenize(value: Any) -> list[str]:
    """검색어와 Todo 텍스트를 비교 가능한 토큰 목록으로 나눈다."""

    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return _TOKEN_PATTERN.findall(text)


def clean_target_query(value: Any) -> str:
    """삭제·수정 명령의 동사와 모호한 수량 표현을 대상 단서에서 제거한다."""

    text = unicodedata.normalize("NFKC", str(value or "")).strip(" .,!?:;\"'")
    title_change = re.match(
        r"(.+?)\s*(?:제목|이름)\s*(?:을|를)?\s*.+?(?:로|으로)\s*(?:바꿔|변경|수정)",
        text,
        flags=re.IGNORECASE,
    )
    if title_change:
        text = title_change.group(1)
    text = re.sub(r"^(?:todo|할\s*일)\s*", "", text, flags=re.IGNORECASE)
    text = _VAGUE_COUNT_PATTERN.sub(" ", text)
    text = re.sub(r"\s+", " ", text)
    for _ in range(3):
        stripped = _ACTION_PATTERN.sub("", text.strip(" .,!?:;\"'"))
        if stripped == text.strip():
            break
        text = stripped
    text = re.sub(r"(?:todo|할\s*일)\s*$", "", text, flags=re.IGNORECASE).strip()
    return text


def rank_todo_candidates(
    items: Iterable[dict[str, Any]] | dict[str, Any],
    query: str | None = None,
    *,
    title_hint: str | None = None,
    subject_hint: str | None = None,
    date_hint: str | None = None,
    folder_hint: str | None = None,
    item_id: str | None = None,
    top_k: int = 20,
) -> dict[str, Any]:
    """인증된 Todo를 점수화해 상위 후보와 선택 메타데이터를 반환한다.

    A candidate needs either a direct id match or enough query-token overlap to
    avoid returning unrelated generic tasks such as another course's "과제".
    The returned ``id`` is intentionally internal; the graph strips it before
    placing options in the API response.
    """

    # 후보 수를 제한해 HITL 화면을 읽기 쉽게 하고 최종 선택은 그래프가 맡는다.
    source_items = _coerce_items(items)
    raw_query = " ".join(part for part in (query, title_hint) if part and str(part).strip())
    cleaned_query = clean_target_query(raw_query)
    query_tokens = tokenize(cleaned_query)
    subject_tokens = tokenize(subject_hint)
    folder_tokens = tokenize(folder_hint)
    normalized_item_id = str(item_id).strip() if item_id else None
    ranked: list[tuple[float, str, dict[str, Any], list[str], str]] = []

    for item in source_items:
        candidate_id = str(item.get("id") or item.get("itemId") or "").strip()
        if not candidate_id:
            continue
        if normalized_item_id and candidate_id != normalized_item_id:
            continue
        title = str(item.get("title") or item.get("summary") or "").strip()
        subject = str(
            item.get("subject") or item.get("courseName") or item.get("course") or ""
        ).strip()
        folder = str(item.get("folderName") or "").strip()
        title_normalized = normalize_text(title)
        subject_normalized = normalize_text(subject)
        folder_normalized = normalize_text(folder)
        haystack_tokens = set(tokenize(f"{title} {subject} {folder}"))
        score = 0.0
        reasons: list[str] = []

        if normalized_item_id:
            score += 1000
            reasons.append("id")
        if cleaned_query:
            query_normalized = normalize_text(cleaned_query)
            if title_normalized == query_normalized:
                score += 100
                reasons.append("title_exact")
            elif query_normalized and query_normalized in title_normalized:
                score += 84
                reasons.append("title_contains")
            elif title_normalized and title_normalized in query_normalized:
                score += 64
                reasons.append("title_prefix")

            matched_tokens = [
                token for token in query_tokens
                if token and any(token in candidate_token for candidate_token in haystack_tokens)
            ]
            overlap = len(set(matched_tokens)) / max(1, len(set(query_tokens)))
            if matched_tokens:
                score += 34 * overlap + sum(min(len(token), 8) for token in set(matched_tokens))
                reasons.append(f"token_overlap:{len(set(matched_tokens))}/{len(set(query_tokens))}")
            if title_normalized:
                similarity = SequenceMatcher(None, query_normalized, title_normalized).ratio()
                score += similarity * 24
                if similarity >= 0.45:
                    reasons.append("title_similarity")
        else:
            # An explicit id is the only unambiguous query-less route.
            score = 1000

        if subject_tokens:
            matched_subject = sum(
                1 for token in subject_tokens if token in subject_normalized or token in title_normalized
            )
            score += 18 * matched_subject
            if matched_subject:
                reasons.append("subject_hint")
        if folder_tokens:
            matched_folder = sum(1 for token in folder_tokens if token in folder_normalized)
            score += 10 * matched_folder
            if matched_folder:
                reasons.append("folder_hint")
        if date_hint and _date_matches(item, date_hint):
            score += 16
            reasons.append("date_hint")

        if not normalized_item_id and cleaned_query and not _is_relevant(
            query_tokens, haystack_tokens, title_normalized, normalize_text(cleaned_query)
        ):
            continue
        if normalized_item_id or score > 0:
            match_type = _match_type(reasons, score)
            ranked.append((score, str(item.get("scheduledDate") or item.get("dueAt") or ""), item, reasons, match_type))

    ranked.sort(
        key=lambda row: (
            -row[0],
            row[1],
            str(row[2].get("title") or "").casefold(),
            str(row[2].get("id") or row[2].get("itemId") or ""),
        )
    )
    limit = max(1, min(int(top_k or 20), 20))
    candidates: list[dict[str, Any]] = []
    for choice, (score, _date, item, reasons, match_type) in enumerate(ranked[:limit], start=1):
        candidates.append(_candidate(item, choice, score, reasons, match_type))
    return {
        "query": cleaned_query,
        "total": len(ranked),
        "candidates": candidates,
    }


def _coerce_items(value: Iterable[dict[str, Any]] | dict[str, Any]) -> list[dict[str, Any]]:
    """백엔드의 list/items 래퍼를 resolver가 처리할 단일 목록으로 통일한다."""

    if isinstance(value, dict):
        for key in ("items", "todos", "scheduled", "library"):
            candidate = value.get(key)
            if isinstance(candidate, list):
                if key in {"scheduled", "library"}:
                    # The backend planner envelope can contain both collections.
                    return [
                        item for collection in (value.get("scheduled", []), value.get("library", []))
                        for item in collection
                        if isinstance(item, dict)
                    ]
                return [item for item in candidate if isinstance(item, dict)]
        return []
    return [item for item in value if isinstance(item, dict)]


def _is_relevant(
    query_tokens: list[str],
    haystack_tokens: set[str],
    title_normalized: str,
    query_normalized: str,
) -> bool:
    """검색 단서와 최소 하나의 필드가 맞는 후보인지 확인한다."""

    if not query_tokens:
        return False
    matched = [token for token in set(query_tokens) if any(token in item for item in haystack_tokens)]
    overlap = len(matched) / max(1, len(set(query_tokens)))
    if query_normalized and query_normalized in title_normalized:
        return True
    if overlap >= 0.6:
        return True
    # A single specific phrase (e.g. "운영체제") is useful even when the
    # title uses an abbreviation and the full subject appears in courseName.
    return any(len(token) >= 3 and any(token in item for item in haystack_tokens) for token in matched) and len(query_tokens) == 1


def _match_type(reasons: list[str], score: float) -> str:
    """점수 근거를 UI·로그용 짧은 matchType으로 변환한다."""

    if "title_exact" in reasons:
        return "exact"
    if "title_contains" in reasons or "title_prefix" in reasons:
        return "title"
    if "subject_hint" in reasons:
        return "subject"
    return "fuzzy" if score >= 25 else "related"


def _candidate(
    item: dict[str, Any], choice: int, score: float, reasons: list[str], match_type: str
) -> dict[str, Any]:
    """원본 Todo에 선택 번호와 유사도 설명을 덧붙인다."""

    scheduled_date = item.get("scheduledDate") or item.get("date")
    location = "보관함" if item.get("inLibrary") is True or scheduled_date is None else "시간표"
    return {
        "id": str(item.get("id") or item.get("itemId")),
        "choice": choice,
        "title": str(item.get("title") or item.get("summary") or "제목 없는 Todo"),
        "subject": item.get("subject") or item.get("courseName") or item.get("course"),
        "courseName": item.get("courseName") or item.get("subject") or item.get("course"),
        "folderName": item.get("folderName"),
        "scheduledDate": scheduled_date,
        "startsAt": item.get("startsAt") or item.get("plannedStartAt"),
        "endsAt": item.get("endsAt") or item.get("plannedEndAt"),
        "location": location,
        "completed": bool(item.get("completed")),
        "important": bool(item.get("important")),
        "score": round(score, 3),
        "matchType": match_type,
        "matchReasons": reasons,
    }


def _date_matches(item: dict[str, Any], date_hint: str) -> bool:
    """Todo의 대표 날짜가 사용자가 준 날짜 단서와 일치하는지 확인한다."""

    needle = str(date_hint).strip()
    if not needle:
        return False
    return any(needle in str(item.get(key) or "") for key in ("scheduledDate", "dueAt", "endsAt", "startsAt"))
