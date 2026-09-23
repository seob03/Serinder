"""해석 중 사용자 입력을 기다리는 상태의 영속 계약."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, StrictInt, StrictStr

from .interpretation_models import Interpretation
from .models import StrictModel


class InterpretationSnapshot(StrictModel):
    snapshot_version: StrictInt = 2
    stage: Literal["interpretation"] = "interpretation"
    parser_version: Literal["atomic-v1"] = "atomic-v1"
    original_question: StrictStr = Field(min_length=1)
    interpretation: Interpretation
    reference_now: datetime
    timezone: StrictStr = "Asia/Seoul"
    interrupt_id: StrictStr = Field(min_length=1)
    scope_summary: StrictStr | None = None
    transition_state: dict[str, Any] | None = None


def load_interpretation_snapshot(raw: dict[str, Any] | None) -> InterpretationSnapshot | None:
    if not isinstance(raw, dict) or raw.get("stage") != "interpretation":
        return None
    return InterpretationSnapshot.model_validate(raw)


__all__ = ["InterpretationSnapshot", "load_interpretation_snapshot"]
