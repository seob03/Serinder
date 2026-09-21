"""승인을 특정 owner와 정확한 ChangeSet revision/digest에 바인딩한다."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, StrictInt, StrictStr

from .changes import ChangeSet, change_set_digest
from .models import StrictModel


class Approval(StrictModel):
    change_set_id: StrictStr = Field(min_length=1)
    request_revision: StrictInt = Field(ge=1)
    change_set_revision: StrictInt = Field(ge=1)
    digest: StrictStr = Field(min_length=1)
    owner: StrictStr = Field(min_length=1)


class ApprovalDecision(StrictModel):
    status: Literal["approved", "rejected"]
    reason: StrictStr | None = None
    change_set: ChangeSet


def approve(
    change_set: ChangeSet,
    approval: Approval,
    owner: str,
) -> ApprovalDecision:
    """현재 proposal과 정확히 일치하는 승인만 한 번 받아들인다."""

    checks = [
        (change_set.status == "awaiting_approval", "CHANGESET_NOT_AWAITING_APPROVAL"),
        (approval.owner == owner, "OWNER_MISMATCH"),
        (approval.change_set_id == change_set.id, "CHANGESET_MISMATCH"),
        (approval.request_revision == change_set.request_revision, "REQUEST_REVISION_MISMATCH"),
        (approval.change_set_revision == change_set.revision, "CHANGESET_REVISION_MISMATCH"),
        (approval.digest == change_set.approval_digest, "DIGEST_MISMATCH"),
        (bool(change_set.approval_digest), "DIGEST_MISSING"),
        (change_set.approval_digest == change_set_digest(change_set), "CHANGESET_TAMPERED"),
    ]
    for valid, reason in checks:
        if not valid:
            return ApprovalDecision(
                status="rejected",
                reason=reason,
                change_set=change_set,
            )
    return ApprovalDecision(
        status="approved",
        change_set=change_set.model_copy(update={"status": "approved"}),
    )


__all__ = ["Approval", "ApprovalDecision", "approve"]
