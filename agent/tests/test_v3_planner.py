"""Planner boundaries are exercised with an injected, offline chat model."""
import asyncio
from copy import deepcopy
from datetime import datetime
import json

import httpx
import pytest
from pydantic import ValidationError

from serinder_agent.config import Settings
from serinder_agent.v3.compiler import compile_action
from serinder_agent.v3.facts import FactStore
from serinder_agent.v3.models import ActionDecision, GoalPlan, Reference


NOW = datetime.fromisoformat('2026-10-12T09:00:00+09:00')


@pytest.mark.parametrize('typed', [False, True])
async def test_revision_serializes_only_scoped_context_without_mutating_completed_goals(typed):
    from serinder_agent.v3 import models
    instance = planner(ChatModel({}))
    assert hasattr(instance, 'revise'), 'Targeted revision stage is missing'
    store = FactStore('revision-run')
    ref = store.add('todo', {'id': 'chosen', 'title': '발표 준비'}, 'todo_resolve', confirmed=True)
    affected = [models.Goal(id='move', kind='move', description='선택한 Todo 이동', depends_on=['done'])]
    completed = [models.Goal(id='done', kind='read', description='선택 전 조회')]
    target = {'ref': ref, 'fact': store.snapshot()[ref], 'authorization': 'private',
              'raw': {'cookie': 'private'}, 'expected_answer': 'fixture-answer'}
    history = [{'role': 'human', 'content': '이동해 줘', 'apiKey': 'private'},
               {'role': 'tool', 'content': 'private'}]
    before = deepcopy((affected, completed, target, history))
    data = {'goals': [{'id': 'move', 'kind': 'delete', 'description': '선택한 Todo 삭제',
                       'depends_on': ['done']}], 'target_behavior': 'preserve'}
    instance.model.result = models.GoalRevision.model_validate(data) if typed else data
    result = await instance.revise('이동 말고 삭제', active_goal_id='move', affected_goals=affected,
                                  completed_goals=completed, confirmed_target=target, now=NOW, history=history)
    assert result.goals[0].kind == 'delete'
    assert result.target_behavior == 'preserve'
    assert instance.model.schemas == [models.GoalRevision]
    payload = json.loads(instance.model.messages[-1][-1].content)
    assert set(payload) == {'question', 'active_goal_id', 'affected_goals', 'completed_goals',
                            'confirmed_target', 'now', 'history'}
    assert payload['question'] == '이동 말고 삭제'
    assert payload['active_goal_id'] == 'move'
    assert payload['now'] == NOW.isoformat()
    assert [g['id'] for g in payload['affected_goals']] == ['move']
    assert payload['completed_goals'] == [completed[0].model_dump()]
    assert set(payload['confirmed_target']) == {'ref', 'fact'}
    assert payload['confirmed_target']['ref'] == ref
    assert payload['confirmed_target']['fact']['value']['id'] == 'chosen'
    assert payload['confirmed_target']['fact']['value']['title'] == '발표 준비'
    assert payload['confirmed_target']['fact']['confirmed'] is True
    assert 'raw' not in payload['confirmed_target']['fact']['value']
    assert 'private' not in instance.model.messages[-1][-1].content
    assert 'fixture-answer' not in instance.model.messages[-1][-1].content
    assert payload['history'] == [{'role': 'user', 'content': '이동해 줘'}]
    assert (affected, completed, target, history) == before
    contract = json.loads(instance.model.messages[-1][0].content)
    assert 'schemas' not in contract
    assert 'GoalRevision' in contract['stage']


@pytest.mark.parametrize('ids', [['move'], ['move', 'new'], ['move', 'follow', 'done'], ['follow', 'done']])
async def test_revision_rejects_omitted_new_and_completed_goal_ids(ids):
    instance = planner(ChatModel({'goals': [
        {'id': goal_id, 'kind': 'delete', 'description': '삭제'} for goal_id in ids],
        'target_behavior': 'preserve'}))
    assert hasattr(instance, 'revise'), 'Targeted revision stage is missing'
    with pytest.raises(ValueError, match='affected goal IDs'):
        await instance.revise('삭제', active_goal_id='move', affected_goals=[
            {'id': 'move', 'kind': 'move', 'description': '이동'},
            {'id': 'follow', 'kind': 'read', 'description': '후속 확인', 'depends_on': ['move']},
        ], completed_goals=[{'id': 'done', 'kind': 'read', 'description': '완료 조회'}],
            confirmed_target=None, now=NOW)


async def test_revision_unavailable_and_transport_errors_fail_closed():
    kwargs = dict(active_goal_id='g', affected_goals=[{'id': 'g', 'kind': 'move', 'description': '이동'}],
                  completed_goals=[], confirmed_target=None, now=NOW)
    instance = planner(None)
    assert hasattr(instance, 'revise'), 'Targeted revision stage is missing'
    with pytest.raises(ValueError, match='unavailable'):
        await instance.revise('삭제', **kwargs)
    with pytest.raises(TimeoutError):
        await planner(ChatModel(TimeoutError('offline'))).revise('삭제', **kwargs)


class ChatModel:
    def __init__(self, result):
        self.result = result
        self.schemas = []
        self.messages = []

    def with_structured_output(self, schema, *, method):
        assert method == 'function_calling'
        self.schemas.append(schema)
        return self

    async def ainvoke(self, messages):
        self.messages.append(messages)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def planner(model):
    from serinder_agent.v3.planner import V3Planner
    return V3Planner(model)


@pytest.mark.parametrize('typed', [False, True])
async def test_goals_accept_structured_models_and_dicts_without_legacy_routing(typed):
    data = {'goals': [
        {'id': 'read', 'description': '공지를 확인', 'kind': 'read'},
        {'id': 'create', 'description': '공지 마감으로 할 일 생성', 'kind': 'create'},
        {'id': 'place', 'description': '생성한 할 일 배치', 'kind': 'place'},
    ]}
    model = ChatModel(GoalPlan.model_validate(data) if typed else data)
    history = [{'role': 'user', 'content': '공지 마감을 써 줘', 'api_key': 'private'}]
    result = await planner(model).goals('공지로 할 일을 만들고 배치해 줘', now=NOW, history=history)
    assert isinstance(result, GoalPlan)
    assert [g.kind for g in result.goals] == ['read', 'create', 'place']
    assert model.schemas == [GoalPlan]
    payload = json.loads(model.messages[-1][-1].content)
    assert payload['now'] == '2026-10-12T09:00:00+09:00'
    assert payload['history'] == [{'role': 'user', 'content': '공지 마감을 써 줘'}]
    assert history[0]['api_key'] == 'private'


@pytest.mark.parametrize('typed', [False, True])
async def test_next_action_preserves_typed_run_references(typed):
    store = FactStore('session')
    target = store.add('todo', {'id': 'chosen-todo', 'title': '발표 준비'}, 'todo_resolve')
    slot = store.add('slot', {'start': NOW.isoformat(), 'end': '2026-10-12T10:00:00+09:00'}, 'schedule_analysis')
    data = {'action': {'kind': 'move_schedule', 'goal_id': 'move',
                       'target': {'ref': target},
                       'start': {'ref': slot, 'field': 'start'}, 'duration': 60}}
    model = ChatModel(ActionDecision.model_validate(data) if typed else data)
    context = {'id': 'session', 'now': NOW, 'facts': store.snapshot(), 'done': ['read'],
               'selection': {'move': target}, 'confirmed_fields': {'move': {'duration': 60}},
               'selected_facts': {'move': {'todo': target, 'slot': slot}},
               'candidates': {'move': [target]}}
    before = deepcopy(context)
    result = await planner(model).next_action(context)
    assert result.kind == 'move_schedule'
    assert result.target.ref == target
    assert result.start.field == 'start'
    assert model.schemas == [ActionDecision]
    assert context == before
    payload = json.loads(model.messages[-1][-1].content)['context']
    assert payload['now'] == NOW.isoformat()
    assert payload['completed_goals'] == ['read']
    assert payload['selections'] == {'move': target}
    assert payload['confirmed_fields'] == {'move': {'duration': 60}}
    assert payload['selected_facts'] == {'move': {'todo': target, 'slot': slot}}
    assert payload['candidates'] == {'move': [target]}
    assert set(payload['facts']) == {target, slot}
    assert payload['facts'][target]['value']['id'] == 'chosen-todo'
    assert payload['facts'][slot]['value']['start'] == NOW.isoformat()
    compiled = compile_action(result, store, now=NOW)
    assert compiled.missing == []
    assert compiled.step.args == {'todoId': 'chosen-todo', 'start': NOW.isoformat(),
                                  'date': '2026-10-12', 'duration': 60}


async def test_next_action_limits_the_structured_schema_to_notice_read_actions():
    model = ChatModel({'action': {'kind': 'search_notices', 'goal_id': 'notice',
                                  'query': '폭력예방교육'}})
    context = {
        'id': 'notice-run',
        'question': '폭력예방교육 공지의 이수 기한을 확인해줘',
        'done': [],
        'failed_goals': {},
        'goals': [{
            'id': 'notice',
            'kind': 'read',
            'description': '폭력예방교육 공지의 이수 기한 확인',
            'completion': {
                'evidence': 'notice_detail',
                'query': '폭력예방교육',
                'required': ['date'],
            },
        }],
    }

    action = await planner(model).next_action(context)

    schema = model.schemas[0]
    mapping = schema.model_json_schema()['properties']['action']['discriminator']['mapping']
    assert action.kind == 'search_notices'
    assert set(mapping) == {'search_notices'}
    assert len(json.dumps(schema.model_json_schema(), ensure_ascii=False)) < 6_000


@pytest.mark.parametrize('field,value', [
    ('args', {'title': 'bad'}), ('steps', []), ('inputBindings', []),
    ('sourcePath', 'free_slots[0].start'), ('description', 'unsupported'), ('approved', True),
])
async def test_invalid_action_rejects_extra_fields_without_mutating_state(field, value):
    model = ChatModel({'action': {'kind': 'create_todo', 'goal_id': 'create', field: value}})
    context = {'question': '할 일 추가', 'facts': [], 'selected': {'ref': 'session:todo:chosen'}}
    before = deepcopy(context)
    with pytest.raises(ValidationError):
        await planner(model).next_action(context)
    assert context == before


async def test_missing_fields_remain_missing_for_compiler_clarification():
    action = await planner(ChatModel({'action': {'kind': 'create_todo', 'goal_id': 'create'}})).next_action({})
    assert action.title is None
    assert action.due_date is None


@pytest.mark.parametrize(('value', 'expected'), [('60분', 60), ('1시간 30분', 90)])
@pytest.mark.parametrize('wrapped', [True, False])
async def test_model_duration_strings_are_normalized_before_strict_action_validation(value, expected, wrapped):
    raw = {
        'kind': 'place_schedule', 'goal_id': 'place',
        'start': '2026-10-12T14:00:00+09:00', 'duration': value,
    }
    action = await planner(ChatModel({'action': raw} if wrapped else raw)).next_action(
        {'goals': [{'id': 'place', 'kind': 'place', 'description': '일정 배치'}]},
    )

    assert action.duration == expected


async def test_goal_schedule_duration_is_normalized_before_strict_validation():
    result = await planner(ChatModel({'goals': [{
        'id': 'create', 'kind': 'create', 'description': '미팅 생성',
        'schedule': {
            'target_intent': 'new', 'title': '테스트회사 미팅',
            'start': '2026-10-13T12:00:00+09:00', 'duration': '60분',
            'duration_source': 'user',
        },
    }]})).goals('내일 12시에 미팅', now=NOW)

    assert result.goals[0].schedule.duration == 60


async def test_revision_schedule_duration_is_normalized_before_strict_validation():
    instance = planner(ChatModel({'goals': [{
        'id': 'place', 'kind': 'place', 'description': '미팅 시간 변경',
        'schedule': {
            'target_intent': 'new', 'title': '테스트회사 미팅',
            'start': '2026-10-13T22:00:00+09:00', 'duration': '1시간 30분',
            'duration_source': 'user',
        },
    }], 'target_behavior': 'preserve'}))

    result = await instance.revise(
        '90분으로 바꿔줘', active_goal_id='place',
        affected_goals=[{'id': 'place', 'kind': 'place', 'description': '미팅 배치'}],
        completed_goals=[], confirmed_target=None, now=NOW,
    )

    assert result.goals[0].schedule.duration == 90


@pytest.mark.parametrize('kind', ['read', 'compare', 'create', 'update', 'delete', 'place', 'move', 'resize', 'remove', 'unsupported'])
async def test_only_read_and_compare_can_be_completed_by_answer(kind):
    model = ChatModel({'action': {'kind': 'answer', 'goal_id': 'goal', 'evidence': [{'ref': 'session:fact:result'}]}})
    context = {'goals': [{'id': 'goal', 'kind': kind, 'description': '사용자 목표'}]}
    if kind in {'read', 'compare'}:
        assert (await planner(model).next_action(context)).kind == 'answer'
    else:
        with pytest.raises(ValueError):
            await planner(model).next_action(context)
        mapping = model.schemas[0].model_json_schema()['properties']['action']['discriminator']['mapping']
        if kind != 'unsupported':
            assert 'answer' not in mapping


async def test_validation_and_transport_failures_are_not_silently_successful():
    with pytest.raises(ValidationError):
        await planner(ChatModel({'goals': []})).goals('조회해 줘', now=NOW)
    with pytest.raises(TimeoutError):
        await planner(ChatModel(TimeoutError('offline timeout'))).next_action({})


async def test_next_action_receives_failed_goals_and_dependency_order():
    model = ChatModel({'action': {'kind': 'list_notices', 'goal_id': 'read'}})
    context = {'id': 'dependency-run', 'done': [], 'failed_goals': {'create': '생성 실패'}, 'goals': [
        {'id': 'create', 'kind': 'create', 'description': 'Todo 생성'},
        {'id': 'place', 'kind': 'place', 'description': '생성한 Todo 배치', 'depends_on': ['create']},
        {'id': 'read', 'kind': 'read', 'description': '별도 공지 확인'},
    ]}
    action = await planner(model).next_action(context)
    payload = json.loads(model.messages[-1][-1].content)['context']
    assert action.goal_id == 'read'
    assert payload['failed_goals'] == {'create': '생성 실패'}
    assert payload['goals'][1]['depends_on'] == ['create']


async def test_context_does_not_expose_settings_auth_or_evaluation_answers():
    model = ChatModel({'action': {'kind': 'list_notices', 'goal_id': 'read'}})
    context = {'question': '공지 조회', 'settings': object(), 'authorization': 'secret-header',
               'expected': 'fixture-answer', 'facts': [{'ref': 'session:notice:new',
               'value': {'title': '세미나', 'apiKey': 'secret-key'}, 'raw': {'cookie': 'secret-cookie'}}]}
    await planner(model).next_action(context)
    payload = json.loads(model.messages[-1][-1].content)['context']
    assert set(payload) == {'question', 'facts', 'ready_goals'}
    assert payload['facts'][0]['value'] == {'title': '세미나'}
    assert 'raw' not in payload['facts'][0]


async def test_interpret_only_returns_requested_fields_without_replanning():
    model = ChatModel({'mode': 'fields', 'fields': {'start': '2026-10-12T14:00:00+09:00'}})
    instance = planner(model)
    pending = {'kind': 'fields', 'fields': ['start'], 'goal_id': 'move', 'action_id': 'pending-move'}
    context = {'selected': Reference(ref='session:todo:chosen')}
    before = deepcopy((pending, context))
    result = await instance.interpret('오늘 오후 두 시', pending, context)
    assert result == {'mode': 'fields', 'fields': {'start': '2026-10-12T14:00:00+09:00'}}
    assert (pending, context) == before
    assert GoalPlan not in model.schemas


@pytest.mark.parametrize('extra', ['title', 'target', 'approved', 'inputBindings'])
async def test_interpret_rejects_unrequested_model_fields_atomically(extra):
    model = ChatModel({'mode': 'fields', 'fields': {'start': '14:00', extra: 'forged'}})
    pending = {'fields': ['start']}
    with pytest.raises(ValueError, match='field'):
        await planner(model).interpret('14시', pending, {})
    assert pending == {'fields': ['start']}


@pytest.mark.parametrize('mode', ['intent_change', 'cancel', 'unknown'])
async def test_interpret_non_field_modes_cannot_smuggle_slot_edits(mode):
    model = ChatModel({'mode': mode, 'fields': {'start': '14:00'}})
    with pytest.raises(ValueError, match='field'):
        await planner(model).interpret('이동 말고 삭제', {'fields': ['start']}, {})
    model.result = {'mode': mode, 'fields': {}}
    assert await planner(model).interpret('이동 말고 삭제', {'fields': ['start']}, {}) == model.result


@pytest.mark.parametrize('reply', [{'approved': True}, {'selected': 2}])
async def test_interpret_rejects_structured_replies_before_model_call(reply):
    model = ChatModel({'mode': 'fields', 'fields': {}})
    with pytest.raises(TypeError):
        await planner(model).interpret(reply, {'fields': []}, {})
    assert model.messages == []


@pytest.mark.parametrize('field', ['approved', 'target', 'notice', 'planner', 'selected', 'candidates'])
async def test_interpret_cannot_overwrite_engine_fields_even_if_pending_lists_them(field):
    model = ChatModel({'mode': 'fields', 'fields': {field: 'forged'}})
    with pytest.raises(ValueError, match='field'):
        await planner(model).interpret('사용자 입력', {'fields': [field]}, {})


async def test_graph_run_context_preserves_completed_goals_and_confirmed_selection():
    from serinder_agent.v3.facts import FactStore

    store = FactStore('real-run')
    ref = store.add('todo', {'id': 'backend-created', 'title': '발표 자료', 'dueAt': '2027-04-08'}, 'create', confirmed=True)
    model = ChatModel({'action': {'kind': 'place_schedule', 'goal_id': 'place', 'target': {'ref': ref}}})
    run = {'id': 'real-run', 'question': '생성 후 배치', 'facts': store.snapshot(),
           'done': ['create'], 'selection': {'place': ref}, 'cookie': 'private',
           'action': {'kind': 'place_schedule', 'goal_id': 'place'},
           'goals': [{'id': 'place', 'kind': 'place', 'description': '생성한 Todo 배치'}]}
    action = await planner(model).next_action(run)
    payload = json.loads(model.messages[-1][-1].content)['context']
    assert action.target.ref == ref
    assert payload['run_id'] == 'real-run'
    assert payload['completed_goals'] == ['create']
    assert payload['selections'] == {'place': ref}
    assert payload['action'] == {'kind': 'place_schedule', 'goal_id': 'place'}
    assert payload['facts'][ref]['kind'] == 'todo'
    assert payload['facts'][ref]['source'] == 'create'
    assert payload['facts'][ref]['confirmed'] is True
    assert payload['facts'][ref]['value']['id'] == 'backend-created'
    assert payload['facts'][ref]['value']['title'] == '발표 자료'
    assert 'raw' not in payload['facts'][ref]['value']
    assert 'cookie' not in payload


async def test_unknown_context_object_is_rejected_without_repr_or_model_call():
    class SecretObject:
        def __repr__(self):
            pytest.fail('Unknown context objects must not be stringified')

    model = ChatModel({'action': {'kind': 'list_notices', 'goal_id': 'read'}})
    with pytest.raises(TypeError):
        await planner(model).next_action({'facts': [SecretObject()]})
    assert model.messages == []


@pytest.mark.parametrize('api_key', [None, '', '  '])
async def test_factory_without_configured_key_never_uses_environment_key(monkeypatch, api_key):
    from serinder_agent.v3.planner import create_v3_planner
    import langchain_openai

    def forbidden(**kwargs):
        pytest.fail('Missing configured key must not construct a live client')

    monkeypatch.setenv('OPENAI_API_KEY', 'environment-must-not-be-used')
    monkeypatch.setattr(langchain_openai, 'ChatOpenAI', forbidden)
    instance = create_v3_planner(Settings(_env_file=None, openai_api_key=api_key))
    result = await instance.goals('공지 보고 할 일 생성', now=NOW)
    assert [g.kind for g in result.goals] == ['unsupported']
    with pytest.raises(ValueError):
        await instance.next_action({})
    assert await instance.interpret('내일', {'fields': ['date']}, {}) == {'mode': 'unknown', 'fields': {}}


@pytest.mark.parametrize('name,effort,expected', [
    ('gpt-5.6-luna', 'medium', {'reasoning_effort': 'medium', 'use_responses_api': True}),
    ('gpt-5.6-luna', 'none', {'reasoning_effort': 'none'}),
    ('gpt-4.1', 'medium', {'temperature': 0}),
])
async def test_factory_reuses_existing_provider_constructor_policy(monkeypatch, name, effort, expected):
    from serinder_agent.v3.planner import create_v3_planner
    import langchain_openai

    captured = []
    def construct(**kwargs):
        captured.append(kwargs)
        return ChatModel({'goals': [{'id': 'read', 'description': '공지 확인', 'kind': 'read'}]})

    monkeypatch.setattr(langchain_openai, 'ChatOpenAI', construct)
    settings = Settings(_env_file=None, openai_api_key='fake-test-key',
                        openai_agent_model=name, openai_task_planner_reasoning_effort=effort)
    result = await create_v3_planner(settings).goals('공지 확인', now=NOW)
    assert result.goals[0].kind == 'read'
    assert captured == [{'api_key': 'fake-test-key', 'model': name, 'timeout': 60.0, **expected}]


async def test_stalled_provider_times_out_and_releases_conversation_lock(monkeypatch):
    import langchain_openai
    from langgraph.checkpoint.memory import MemorySaver
    from serinder_agent.graph_v3 import run_agent_v3
    from serinder_agent.v3.planner import create_v3_planner

    entered = asyncio.Event()
    timeout_elapsed = asyncio.Event()
    answers = iter([
        {'goals': [{'id': 'create', 'kind': 'create', 'description': '새 할 일'}]},
        {'action': {'kind': 'create_todo', 'goal_id': 'create'}},
    ])

    async def provider(request):
        if not entered.is_set():
            entered.set()
            # MockTransport does not enforce network deadlines. Advance the
            # provider clock explicitly, respecting the real SDK's timeout.
            await timeout_elapsed.wait()
            if request.extensions['timeout']['read'] is None:
                await asyncio.Future()
            raise httpx.ReadTimeout('provider stopped responding', request=request)
        name = json.loads(request.content)['tools'][0]['function']['name']
        return httpx.Response(200, json={
            'id': 'chatcmpl-offline', 'object': 'chat.completion', 'created': 0, 'model': 'gpt-4.1',
            'choices': [{'index': 0, 'finish_reason': 'tool_calls', 'message': {
                'role': 'assistant', 'content': None, 'tool_calls': [{
                    'id': 'call-offline', 'type': 'function',
                    'function': {'name': name, 'arguments': json.dumps(next(answers))},
                }],
            }}],
            'usage': {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0},
        })

    real_model = langchain_openai.ChatOpenAI
    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as transport:
        def construct(**kwargs):
            # Exercise the real provider adapter without network calls or SDK
            # retry delays; its retry policy is independent of lock release.
            return real_model(**kwargs, http_async_client=transport, max_retries=0)

        monkeypatch.setattr(langchain_openai, 'ChatOpenAI', construct)
        instance = create_v3_planner(Settings(_env_file=None, openai_api_key='fake-test-key',
                                               openai_agent_model='gpt-4.1'))
        saver = MemorySaver()
        async def query():
            return await run_agent_v3('할 일 만들어 줘', 'fixture-session', object(),
                planner=instance, checkpointer=saver, thread_id='provider-timeout', now=NOW)

        tasks = [asyncio.create_task(query())]
        try:
            await asyncio.wait_for(entered.wait(), timeout=2)
            tasks.append(asyncio.create_task(query()))
            await asyncio.sleep(0)
            assert not tasks[1].done()
            timeout_elapsed.set()
            failed, recovered = await asyncio.wait_for(asyncio.gather(*tasks), timeout=2)
            assert failed.status == 'error'
            assert '안전하게 해석하지 못했습니다' in failed.answer
            assert 'APITimeoutError' not in failed.answer
            assert any(event.get('reason') == 'APITimeoutError'
                       for event in failed.metadata['events'])
            assert recovered.status == 'needs_input'
            assert recovered.metadata['missingFields'] == ['title']
            assert recovered.metadata['runId'] != failed.metadata['runId']
            assert instance.model.request_timeout == 60.0
            assert instance.model.root_async_client.timeout == 60.0
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            instance.model.root_client.close()
