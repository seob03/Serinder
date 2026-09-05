"""Agent 모듈이 공유하는 작은 값 변환·오류 메시지 helper."""

from __future__ import annotations

import re
from typing import Any

from .models import AgentIntent


def coerce_intent(value: Any) -> AgentIntent:
    """체크포인트·외부 입력의 값을 유효한 AgentIntent로 안전하게 복원한다."""

    try:
        return value if isinstance(value, AgentIntent) else AgentIntent(value)
    except (ValueError, TypeError):
        return AgentIntent.UNSUPPORTED


def safe_error_message(exc: Exception) -> str:
    """자격 증명을 가린 provider 진단 메시지만 로그용으로 노출한다."""

    message = str(exc).replace("\r", " ").replace("\n", " ")
    message = re.sub(r"(?i)(sk-[a-z0-9_-]+)", "[REDACTED]", message)
    message = re.sub(
        r"(?i)(authorization|api[-_]?key|token|secret|password)(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        message,
    )
    return message if len(message) <= 240 else message[:237] + "..."
