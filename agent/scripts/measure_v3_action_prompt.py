#!/usr/bin/env python3
"""Measure the deterministic prompt payload for a DC01-style action decision."""
from __future__ import annotations

import asyncio
import json

from serinder_agent.v3.planner import V3Planner


class CaptureModel:
    def __init__(self) -> None:
        self.schema = None
        self.messages = None

    def with_structured_output(self, schema, *, method):
        if method != "function_calling":
            raise ValueError("measurement expects function_calling")
        self.schema = schema
        return self

    async def ainvoke(self, messages):
        self.messages = messages
        return {
            "action": {
                "kind": "search_notices",
                "goal_id": "notice",
                "query": "폭력예방교육",
            }
        }


async def measure() -> dict[str, int]:
    model = CaptureModel()
    context = {
        "id": "measure-notice-run",
        "question": "폭력예방교육 공지의 이수 기한을 확인하고 이번 주 Todo로 등록해줘",
        "done": [],
        "failed_goals": {},
        "goals": [
            {
                "id": "notice",
                "kind": "read",
                "description": "폭력예방교육 공지의 이수 기한 확인",
                "completion": {
                    "evidence": "notice_detail",
                    "query": "폭력예방교육",
                    "required": ["date"],
                },
            },
            {
                "id": "create",
                "kind": "create",
                "description": "폭력예방교육 Todo 생성",
                "depends_on": ["notice"],
            },
        ],
    }
    action = await V3Planner(model).next_action(context)
    schema = model.schema.model_json_schema()
    mapping = schema["properties"]["action"]["discriminator"]["mapping"]
    message_chars = sum(len(message.content) for message in model.messages)
    schema_chars = len(json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
    return {
        "prompt_budget_chars": message_chars + schema_chars,
        "message_chars": message_chars,
        "schema_chars": schema_chars,
        "fewshot_pairs": (len(model.messages) - 2) // 2,
        "allowed_action_count": len(mapping),
        "action_valid": int(action.kind == "search_notices"),
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(measure()), ensure_ascii=False))
