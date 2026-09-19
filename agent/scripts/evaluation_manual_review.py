"""Offline semantic review of JSON-ready ``graph-v3-fresh-e2e/1`` sources.

``export_blinded_cases(source)`` exports factual evidence, never execution plans
or scores. IDs and order are deterministic for the frozen source. The entire
source (including its automatic scores) and contract are independently hashed.

``apply_manual_review(source, review)`` accepts schema
``t22-blinded-manual-review/1``, reviewer attribution, ``blinded: true``, the two
exported hashes and decisions containing reviewId, criterionId, verdict,
rationale and evidence. Evidence strings are RFC 6901 pointers into the exported
packet, e.g. ``/cases/0/transcript/1/answer``. At least one pointer must refer to
actual returned or stored evidence; criteria and oracle alone cannot establish
an observed outcome. Pointer validity does not establish semantic truth: an
attributed reviewer must make that judgment.

The caller owns automatic rescoring and must supply a complete fresh source
(including runner-generated missing-case records). Applying review never reruns
graphs, models or automatic scoring. Pass/fail resolves only pending manual
markers. Other failures and unknowns, the original score and denominator remain.
Returned objects are detached copies. Never include the private source in a
reviewer handoff. This module intentionally does not import the fresh runner.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import hmac
import json
import re
from typing import Any


SOURCE_SCHEMA = "graph-v3-fresh-e2e/1"
PACKET_SCHEMA = "t22-blinded-manual-cases/1"
REVIEW_SCHEMA = "t22-blinded-manual-review/1"
VERDICTS = ("pass", "fail", "unverifiable")

# Only public fields are selected at envelope boundaries. This additional filter
# removes graph bookkeeping occasionally embedded inside returned data/results.
_PRIVATE_KEYS = {
    "version", "graphversion", "runindex", "runid", "threadid", "caseid",
    "metadata", "checkpoints", "actor", "actorcalls", "planner", "plannermode",
    "model", "modelcalls", "llmcalls", "prompt", "prompts", "plan", "plans",
    "planid", "plansteps", "taskplan", "intentplan", "goals", "goalid",
    "actionid", "refs", "ref", "stepid", "requiredsteps", "acceptableroutes",
    "score", "verdict", "automaticverdict",
}
_EVIDENCE_ROOTS = {"oracle", "initialTodos", "storedState", "transcript", "response"}
_OBSERVATION_ROOTS = {"storedState", "transcript", "response"}


def _digest(value: Any) -> str:
    # Source has already passed runner.safe_json. Match runner.digest exactly;
    # do not stringify arbitrary Python objects or hash a redacted projection.
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def _nonblank(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _public_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _public_value(item) for key, item in value.items()
                if re.sub(r"[^a-z]", "", key.lower()) not in _PRIVATE_KEYS}
    if isinstance(value, list):
        return [_public_value(item) for item in value]
    return deepcopy(value)


def _returned_output(item: Any) -> Any:
    if not isinstance(item, dict):
        return item
    reported = {key: item[key] for key in ("status", "error", "message") if key in item}
    if "output" not in item:
        return reported
    output = deepcopy(item["output"])
    if reported:
        output = output if isinstance(output, dict) else {"value": output}
        output["reportedOutcome"] = reported
    return output


def _public_data(data: Any) -> list:
    """Unwrap persisted execution outputs without routing labels."""
    if data is None:
        return []
    envelope = None
    if isinstance(data, dict) and isinstance(data.get("steps"), dict):
        envelope = "steps"
        outputs = list(data["steps"].values())
    elif isinstance(data, dict) and isinstance(data.get("results"), list):
        envelope = "results"
        outputs = [_returned_output(item) for item in data["results"]]
    else:
        outputs = data if isinstance(data, list) else [data]
    outputs = _public_value(outputs)
    if envelope:
        extra = _public_value({key: value for key, value in data.items() if key != envelope})
        if extra:
            outputs.append(extra)
    return outputs


def _public_response(response: dict | None) -> dict | None:
    if response is None:
        return None
    result = {"status": response.get("status"), "answer": response.get("answer"),
              "data": _public_data(response.get("data")),
              "evidence": _public_value(response.get("evidence") or [])}
    if "hitlReply" in response:
        result["hitlReply"] = _public_value(response["hitlReply"])
    metadata = response.get("metadata") or {}
    # These are actually displayed choices, not hidden identity from a plan or
    # facts store. Preserve labels/ordinal and resource fields under one name.
    choices = metadata.get("candidateOptions", metadata.get("candidates"))
    if isinstance(choices, list):
        result["choices"] = _public_value(choices)
    if response.get("status") == "awaiting_approval":
        actions = metadata.get("actions")
        if not isinstance(actions, list):
            pending = metadata.get("pendingAction")
            actions = [pending] if isinstance(pending, dict) else []
        result["proposedChanges"] = [
            {"operation": action.get("operation"), "fields": _public_value(action.get("args") or {})}
            for action in actions if isinstance(action, dict)
        ]
    return result


def _index_source(source: dict) -> tuple[dict, list]:
    if not isinstance(source, dict) or source.get("schemaVersion") != SOURCE_SCHEMA:
        raise ValueError("manual review requires a fresh source schema")
    contract = source.get("contract")
    if not isinstance(contract, dict) or not isinstance(contract.get("cases"), list):
        raise ValueError("source must contain its scoring contract")
    cases = {}
    for case in contract["cases"]:
        if (not isinstance(case, dict) or not _nonblank(case.get("id"))
                or case["id"] in cases or not _nonblank(case.get("query"))):
            raise ValueError("source has duplicate or invalid contract cases")
        criteria = (case.get("expectedOutcome") or {}).get("manualReview") or []
        ids = set()
        if not isinstance(criteria, list):
            raise ValueError("manual criteria must be a list")
        for criterion in criteria:
            if (not isinstance(criterion, dict) or not _nonblank(criterion.get("id"))
                    or criterion["id"] in ids or not _nonblank(criterion.get("criterion"))):
                raise ValueError("source has duplicate or incomplete manual criteria")
            ids.add(criterion["id"])
        cases[case["id"]] = case
    if not isinstance(source.get("runs"), list) or not source["runs"]:
        raise ValueError("source must contain completed run records")
    entries = []
    for run_index, run in enumerate(source["runs"]):
        if not isinstance(run, dict) or not isinstance(run.get("results"), list):
            raise ValueError("source must contain run results")
        seen = set()
        for record in run["results"]:
            case_id = record.get("caseId") if isinstance(record, dict) else None
            if not isinstance(case_id, str) or case_id in seen or case_id not in cases:
                raise ValueError("source has duplicate or unknown result cases")
            case = cases[case_id]
            if record.get("question") != case["query"]:
                raise ValueError("saved query differs from scoring contract")
            score = record.get("score")
            if (not isinstance(score, dict) or score.get("verdict") not in VERDICTS
                    or not isinstance(score.get("failures"), list)
                    or not isinstance(score.get("unverifiable"), list)):
                raise ValueError("source requires automatic scores before manual review")
            seen.add(case_id)
            entries.append((run_index, case_id, case, record))
        if seen != set(cases):
            raise ValueError("source denominator incomplete; runner must record missing cases first")
    return cases, entries


def _packet_and_mapping(source: dict) -> tuple[dict, dict]:
    _, entries = _index_source(source)
    contract = source["contract"]
    trace_hash = _digest(source)
    # Domain-separated source-derived key is never exported. Using the public
    # trace hash itself would let a reviewer enumerate (runIndex, known caseId).
    identity_key = bytes.fromhex(_digest({"purpose": "t22-private-review-identity/1", "source": source}))
    packet = {"schemaVersion": PACKET_SCHEMA, "blinded": True,
              "contractSha256": _digest(contract), "traceSha256": trace_hash,
              "cases": [], "omitted": {"count": 0, "reason": "no_manual_criteria"}}
    mapping = {}
    for run_index, case_id, case, record in entries:
        criteria = (case.get("expectedOutcome") or {}).get("manualReview") or []
        if not criteria:
            packet["omitted"]["count"] += 1
            continue
        review_id = hmac.new(identity_key,
                             json.dumps([run_index, case_id], ensure_ascii=False).encode(),
                             hashlib.sha256).hexdigest()
        mapping[review_id] = (run_index, case_id)
        stored = record.get("storedState")
        packet["cases"].append({
            "reviewId": review_id, "query": case["query"],
            "criteria": [{"id": item["id"], "criterion": item["criterion"]} for item in criteria],
            # Full raw fixture is intentional: absence, collisions and preservation
            # cannot be judged from just the targets expected by an automatic check.
            "oracle": {"referenceNow": contract.get("referenceNow"),
                       "timezone": contract.get("timezone"),
                       "fixture": deepcopy(contract.get("fixtureSnapshot"))},
            "initialTodos": deepcopy(record.get("initialTodos")),
            "storedState": ({key: deepcopy(stored[key]) for key in ("todos", "complete") if key in stored}
                            if isinstance(stored, dict) else None),
            "transcript": [_public_response(turn) for turn in record.get("transcript", [])],
            "response": _public_response(record.get("response")),
        })
    packet["cases"].sort(key=lambda item: item["reviewId"])
    return packet, mapping


def export_blinded_cases(source: dict) -> dict:
    """Return a detached, stable packet with no private run/case mapping."""
    return _packet_and_mapping(source)[0]


def _evidence_root(packet: dict, index: int, pointer: Any) -> str:
    if not isinstance(pointer, str) or not pointer.startswith(f"/cases/{index}/"):
        raise ValueError("evidence must point into this blinded case")
    parts = pointer.split("/")[1:]
    if len(parts) < 3 or parts[2] not in _EVIDENCE_ROOTS:
        raise ValueError("evidence must reference factual source or actual observation")
    value: Any = packet
    try:
        for part in parts:
            if re.search(r"~(?![01])", part):
                raise ValueError()
            part = part.replace("~1", "/").replace("~0", "~")
            if isinstance(value, list):
                if not re.fullmatch(r"0|[1-9][0-9]*", part):
                    raise ValueError()
                value = value[int(part)]
            elif isinstance(value, dict):
                value = value[part]
            else:
                raise ValueError()
        if value is None or value == [] or value == {} or (isinstance(value, str) and not value.strip()):
            raise ValueError()
    except (KeyError, IndexError, TypeError, ValueError):
        raise ValueError("evidence pointer is unbound, empty or unsupported") from None
    return parts[2]


def _validate_review(source: dict, review: dict, packet: dict, mapping: dict) -> dict:
    if not isinstance(review, dict):
        raise ValueError("manual review must be an attributed hash-bound object")
    reviewer = review.get("reviewer")
    attributed = _nonblank(reviewer) or (isinstance(reviewer, dict)
                                        and (_nonblank(reviewer.get("name")) or _nonblank(reviewer.get("id"))))
    if (review.get("schemaVersion") != REVIEW_SCHEMA or review.get("blinded") is not True
            or not attributed or not isinstance(review.get("decisions"), list)
            or any(review.get(key) != packet[key] for key in ("contractSha256", "traceSha256"))):
        raise ValueError("manual review must be attributed, blinded and hash-bound")
    locations = {case["reviewId"]: (index, case) for index, case in enumerate(packet["cases"])}
    scores = {(i, record["caseId"]): record["score"] for i, run in enumerate(source["runs"])
              for record in run["results"]}
    decisions = {}
    seen = set()
    for decision in review["decisions"]:
        if not isinstance(decision, dict):
            raise ValueError("invalid manual decision")
        review_id, criterion_id = decision.get("reviewId"), decision.get("criterionId")
        if not isinstance(review_id, str) or review_id not in locations or not isinstance(criterion_id, str):
            raise ValueError("unknown review or criterion ID")
        index, case = locations[review_id]
        key = (review_id, criterion_id)
        if (key in seen or criterion_id not in {item["id"] for item in case["criteria"]}
                or decision.get("verdict") not in VERDICTS or not _nonblank(decision.get("rationale"))
                or not isinstance(decision.get("evidence"), list) or not decision["evidence"]):
            raise ValueError("duplicate, unknown or incomplete manual decision")
        roots = {_evidence_root(packet, index, pointer) for pointer in decision["evidence"]}
        if not roots & _OBSERVATION_ROOTS:
            raise ValueError("manual decision needs actual returned or stored evidence")
        target = mapping[review_id]
        if decision["verdict"] != "unverifiable":
            score = scores[target]
            marker = "manual_review:" + criterion_id
            if any(marker not in assessment.get("unverifiable", [])
                   for assessment in (score, score.get("outcome") or {})):
                raise ValueError("decision can resolve only pending manual_review markers")
        seen.add(key)
        decisions.setdefault(target, []).append(decision)
    return decisions


def _adjudicate_manual(score, decisions):
    """수동 의무만 해소하고 자동 실패와 증거 누락은 보존한다."""

    result = deepcopy(score)
    for decision in decisions:
        if decision["verdict"] == "unverifiable":
            continue
        marker = "manual_review:" + decision["criterionId"]
        for assessment in (result, result["outcome"]):
            assessment["unverifiable"] = [item for item in assessment["unverifiable"] if item != marker]
            if decision["verdict"] == "fail":
                assessment["failures"].append("manual_review_failed:" + decision["criterionId"])
            assessment["verdict"] = "fail" if assessment["failures"] else (
                "unverifiable" if assessment["unverifiable"] else "pass")
            assessment["passed"] = assessment["verdict"] == "pass"
    return result


def apply_manual_review(source: dict, review: dict) -> dict:
    """Validate the entire review, then apply only manual policy to a copy."""
    packet, mapping = _packet_and_mapping(source)
    decisions = _validate_review(source, review, packet, mapping)
    result = deepcopy(source)
    result.update(mode="blinded-manual-review", newModelCalls=0, manualReview=deepcopy(review),
                  manualReviewProvenance={
                      "schemaVersion": REVIEW_SCHEMA, "contractSha256": packet["contractSha256"],
                      "traceSha256": packet["traceSha256"], "packetSha256": _digest(packet),
                      "reviewSha256": _digest(review), "automaticScoring": "preserved_from_source",
                  })
    for run_index, run in enumerate(result["runs"]):
        for record in run["results"]:
            record.setdefault("originalRecordedScore", deepcopy(record["score"]))
            record["automaticScore"] = deepcopy(record["score"])
            selected = decisions.get((run_index, record["caseId"]), [])
            record["score"] = _adjudicate_manual(record["score"], selected)
            record["manualDecisions"] = deepcopy(selected)
        rows = run["results"]
        total = len(rows)
        passed = sum(row["score"]["passed"] for row in rows)
        run["summary"] = {**run.get("summary", {}), "total": total, "passed": passed,
                          "passRate": passed / total if total else 0,
                          "verdictCounts": {verdict: sum(row["score"]["verdict"] == verdict for row in rows)
                                            for verdict in VERDICTS}}
    return result
