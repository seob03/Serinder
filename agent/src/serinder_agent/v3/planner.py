"""Injectable v3 semantic planner; compilation and execution belong to the graph."""
from __future__ import annotations

from datetime import datetime

from ..config import Settings
from .models import Action, ActionDecision, Goal, GoalPlan, GoalRevision, parse_action
from .input_values import normalize_model_input
from .prompts import (
    HITLInterpretation, action_decision_schema, action_messages, context_data, goal_messages,
    interpretation_messages, revision_messages,
)


# Entity references and approval are never natural-language slot values.
_SLOT_FIELDS = frozenset({
    'query', 'course_name', 'period', 'title', 'due_date', 'subject', 'completed',
    'start', 'date', 'duration',
})


class V3Planner:
    def __init__(self, model):
        self.model = model

    async def _invoke(self, schema, messages):
        try:
            runnable = self.model.with_structured_output(
                schema, method='function_calling', include_raw=True,
            )
        except TypeError as exc:
            if 'include_raw' not in str(exc):
                raise
            runnable = self.model.with_structured_output(schema, method='function_calling')
        # LangChain returns a Pydantic instance; injected providers may return a
        # mapping. Never assume a JSON string or stringify an AIMessage/repr.
        envelope = await runnable.ainvoke(messages)
        result = envelope
        parsing_error = None
        if isinstance(envelope, dict) and {'raw', 'parsed', 'parsing_error'} <= set(envelope):
            result = envelope.get('parsed')
            parsing_error = envelope.get('parsing_error')
            if result is None:
                raw = envelope.get('raw')
                calls = getattr(raw, 'tool_calls', None) or []
                if calls:
                    result = calls[0].get('args')
        if result is None:
            raise parsing_error or ValueError('structured model returned no parsed value')
        try:
            return schema.model_validate(normalize_model_input(result))
        except ValueError:
            # Some providers unwrap a single-field dynamic response schema and
            # return the discriminated action itself. Re-apply only that known
            # wrapper; all action fields still pass through the same schema.
            raw = normalize_model_input(
                result.model_dump() if hasattr(result, 'model_dump') else result
            )
            if (set(schema.model_fields) == {'action'} and isinstance(raw, dict)
                    and {'kind', 'goal_id'} <= set(raw)):
                return schema.model_validate({'action': raw})
            raise

    async def goals(
        self, question: str, *, now: datetime, history: list | None = None,
        feedback: str | None = None,
    ) -> GoalPlan:
        if self.model is None:
            return GoalPlan.model_validate({'goals': [{
                'id': 'unavailable', 'kind': 'unsupported',
                'description': '모델 인증 설정이 없어 요청을 안전하게 계획할 수 없습니다.',
            }]})
        return await self._invoke(
            GoalPlan, goal_messages(question, now=now, history=history, feedback=feedback),
        )

    async def revise(
        self, question: str, *, active_goal_id: str,
        affected_goals: list[Goal | dict], completed_goals: list[Goal | dict],
        confirmed_target: dict | None, now: datetime, history: list | None = None,
    ) -> GoalRevision:
        """Propose replacements only; selections, approval and merging stay in the graph."""
        if self.model is None:
            raise ValueError('V3 planner is unavailable without a configured model')
        affected = GoalRevision.model_validate({'goals': affected_goals}).goals
        completed = [Goal.model_validate(goal) for goal in completed_goals]
        affected_ids = {goal.id for goal in affected}
        if active_goal_id not in affected_ids:
            raise ValueError('active goal must belong to affected goal IDs')
        if affected_ids & {goal.id for goal in completed}:
            raise ValueError('completed goals are read-only, outside affected goal IDs')
        revision = await self._invoke(GoalRevision, revision_messages(
            question, active_goal_id=active_goal_id, affected_goals=affected,
            completed_goals=completed, confirmed_target=confirmed_target, now=now, history=history,
        ))
        if {goal.id for goal in revision.goals} != affected_ids:
            raise ValueError('revision must contain exactly the affected goal IDs')
        return revision

    async def next_action(self, context: dict) -> Action:
        if self.model is None:
            raise ValueError('V3 planner is unavailable without a configured model')
        decision = await self._invoke(action_decision_schema(context), action_messages(context))
        action = parse_action(decision.action)
        if action.kind == 'answer':
            goals = context_data(context).get('goals', [])
            if isinstance(goals, dict):
                goals = goals.get('goals', list(goals.values()))
            goal = next((g for g in goals if g.get('id') == action.goal_id), None)
            if goal is None or goal.get('kind') not in {'read', 'compare'}:
                raise ValueError('answer requires a known read or compare goal; engine completes mutations')
        return action

    async def interpret(self, reply: str, pending: dict, context: dict) -> dict:
        """Interpret free text only; graph owns structured selections/approvals.

        Reject an out-of-scope response atomically instead of silently applying
        its valid subset. The caller can clarify/retry with pending unchanged.
        """
        if not isinstance(reply, str):
            raise TypeError('Structured replies must be handled by the graph')
        if self.model is None:
            return {'mode': 'unknown', 'fields': {}}
        decision = await self._invoke(HITLInterpretation, interpretation_messages(reply, pending, context))
        allowed = set(pending.get('fields') or []) & _SLOT_FIELDS
        unexpected = set(decision.fields) - allowed
        if unexpected:
            raise ValueError('Interpretation contains unexpected fields')
        return decision.model_dump(exclude_none=True)


def create_v3_planner(settings: Settings) -> V3Planner:
    """설정된 모델 옵션으로 v3 planner를 생성한다."""
    if not settings.openai_api_key or not settings.openai_api_key.strip():
        return V3Planner(None)

    from langchain_openai import ChatOpenAI

    kwargs = {'api_key': settings.openai_api_key, 'model': settings.openai_agent_model, 'timeout': 60.0}
    if settings.openai_agent_model.lower().startswith('gpt-5.6'):
        kwargs['reasoning_effort'] = settings.openai_task_planner_reasoning_effort
        if settings.openai_task_planner_reasoning_effort != 'none':
            kwargs['use_responses_api'] = True
    else:
        kwargs['temperature'] = 0
    return V3Planner(ChatOpenAI(**kwargs))
