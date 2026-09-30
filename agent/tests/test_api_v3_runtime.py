from fastapi.testclient import TestClient

from serinder_agent.chat_store import ChatStore, owner_key_from_cookie
from serinder_agent.config import Settings
from serinder_agent.main import create_app
from serinder_agent.models import AgentIntent, AgentResponse


class ReadBackend:
    async def get_notice_list(self, cookie):
        return {"notices": [], "lastSyncedAt": None}


def test_thread_api_no_longer_exposes_graph_version(tmp_path):
    store = ChatStore(tmp_path / "agent.sqlite3")
    client = TestClient(
        create_app(
            ReadBackend(),
            settings=Settings(openai_api_key=None),
            chat_store=store,
            v3_planner=object(),
        )
    )

    response = client.post(
        "/agent/threads",
        json={"title": "v3 전용"},
        headers={"Cookie": "JSESSIONID=v3-only-thread"},
    )

    assert response.status_code == 201
    assert "graphVersion" not in response.json()
    columns = {
        row["name"]
        for row in store._connection.execute("PRAGMA table_info(chat_threads)").fetchall()
    }
    assert "graph_version" not in columns
    store.close()


def test_query_always_runs_v3_with_v3_dependencies(tmp_path, monkeypatch):
    import serinder_agent.main as main

    calls = []

    async def run_v3(question, cookie, backend, **kwargs):
        calls.append((question, cookie, backend, kwargs))
        return AgentResponse(
            intent=AgentIntent.UNSUPPORTED,
            answer="v3 실행",
            status="completed",
            threadId=kwargs["thread_id"],
            metadata={"graphVersion": "v3"},
        )

    monkeypatch.setattr(main, "run_agent_v3", run_v3, raising=False)
    planner = object()
    store = ChatStore(tmp_path / "agent.sqlite3")
    app = create_app(
        ReadBackend(),
        settings=Settings(openai_api_key=None),
        chat_store=store,
        v3_planner=planner,
    )
    client = TestClient(app)
    headers = {"Cookie": "JSESSIONID=v3-only-query"}
    created = client.post("/agent/threads", json={}, headers=headers)
    thread_id = created.json()["threadId"]

    response = client.post(
        "/agent/query",
        json={"threadId": thread_id, "question": "공지 목록 보여줘"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["metadata"]["graphVersion"] == "v3"
    assert len(calls) == 1
    kwargs = calls[0][3]
    assert kwargs["planner"] is planner
    assert kwargs["journal"] is store.v3_journal
    assert kwargs["owner"] == owner_key_from_cookie(headers["Cookie"])
    assert kwargs["checkpointer"] is app.state.checkpointer
    store.close()


def test_query_projects_internal_graph_data_before_http_and_chat_persistence(tmp_path, monkeypatch):
    import serinder_agent.main as main

    async def run_v3(question, cookie, backend, **kwargs):
        return AgentResponse(
            intent=AgentIntent.COMPOSITE_READ,
            answer='삼성전자 미팅 일정을 등록했습니다.',
            status='completed',
            threadId=kwargs['thread_id'],
            data={'results': [
                {'goalId': 'place', 'tool': 'todo_resolve', 'output': {'candidates': [{
                    'id': 'private-todo-id', 'title': '삼성전자 미팅', 'score': 164.0,
                    'matchReasons': ['title_exact'], 'raw': {'secret': 'SECRET_RAW'},
                }]}},
                {'goalId': 'place', 'tool': 'schedule_mutation', 'output': {
                    'status': 'placed', 'todo': {
                        'id': 'private-todo-id', 'type': 'PERSONAL_TODO', 'title': '삼성전자 미팅',
                        'startsAt': '2026-09-20T12:00:00+09:00',
                        'endsAt': '2026-09-20T13:00:00+09:00', 'scheduledDate': '2026-09-20',
                        'allDay': True, 'raw': {'secret': 'SECRET_RAW'},
                    },
                }},
            ]},
            metadata={
                'graphVersion': 'v3', 'executionStatus': 'satisfied', 'runId': 'private-run-id',
                'goals': [{'id': 'place', 'kind': 'place', 'description': '미팅 배치'}],
                'facts': {'private-ref': {'value': {'id': 'private-todo-id'}}},
                'events': [{'type': 'write_verified', 'payload': {'id': 'private-todo-id'}}],
                'stepResults': {'private-step': {'raw': 'SECRET_RAW'}},
            },
        )

    monkeypatch.setattr(main, 'run_agent_v3', run_v3)
    store = ChatStore(tmp_path / 'public-response.sqlite3')
    client = TestClient(create_app(
        ReadBackend(), Settings(openai_api_key=None), chat_store=store, v3_planner=object(),
    ))
    headers = {'Cookie': 'JSESSIONID=public-response'}
    thread_id = client.post('/agent/threads', json={}, headers=headers).json()['threadId']

    response = client.post('/agent/query', json={
        'threadId': thread_id, 'question': '미팅 배치',
    }, headers=headers)

    assert response.status_code == 200
    public = response.json()
    serialized = response.text
    for forbidden in (
        'private-todo-id', 'private-run-id', 'private-ref', 'private-step',
        'SECRET_RAW', 'score', 'matchReasons', 'facts', 'events', 'stepResults',
    ):
        assert forbidden not in serialized
    assert [result['tool'] for result in public['data']['results']] == ['schedule_mutation']
    assert public['data']['results'][0]['output']['todo']['id'] == 'item-1'
    messages = client.get(f'/agent/threads/{thread_id}/messages', headers=headers).json()
    saved = next(message['payload'] for message in messages if message['role'] == 'ai')
    assert saved == public
    store.close()


def test_query_projects_approval_metadata_without_target_ids_or_before_snapshots(tmp_path, monkeypatch):
    import serinder_agent.main as main

    async def run_v3(question, cookie, backend, **kwargs):
        return AgentResponse(
            intent=AgentIntent.COMPOSITE_READ,
            answer='다음 변경을 승인하시겠어요?\n미팅 일정 배치: 2026-09-20 12:00–13:00',
            status='awaiting_approval',
            threadId=kwargs['thread_id'],
            metadata={
                'graphVersion': 'v3', 'interruptId': 'public-interrupt',
                'pendingKind': 'approval', 'missingFields': [],
                'pendingAction': {
                    'tool': 'schedule_mutation', 'operation': 'place',
                    'args': {'todoId': 'private-todo-id', 'start': '2026-09-20T12:00:00+09:00'},
                    'before': {'target': {'id': 'private-todo-id'}, 'ids': ['private-todo-id']},
                },
                'actions': [{
                    'tool': 'schedule_mutation', 'operation': 'place', 'goalId': 'place',
                    'args': {
                        'todoId': 'private-todo-id', 'start': '2026-09-20T12:00:00+09:00',
                        'duration': 60,
                    },
                }],
                'facts': {'private-ref': {'id': 'private-todo-id'}},
            },
        )

    monkeypatch.setattr(main, 'run_agent_v3', run_v3)
    store = ChatStore(tmp_path / 'public-approval.sqlite3')
    client = TestClient(create_app(
        ReadBackend(), Settings(openai_api_key=None), chat_store=store, v3_planner=object(),
    ))
    headers = {'Cookie': 'JSESSIONID=public-approval'}
    thread_id = client.post('/agent/threads', json={}, headers=headers).json()['threadId']

    response = client.post('/agent/query', json={
        'threadId': thread_id, 'question': '미팅 배치',
    }, headers=headers)

    assert response.status_code == 200
    public = response.json()
    assert public['metadata']['interruptId'] == 'public-interrupt'
    assert public['metadata']['actions'][0]['args'] == {
        'start': '2026-09-20T12:00:00+09:00', 'duration': 60,
    }
    assert 'pendingAction' not in public['metadata']
    assert 'private-todo-id' not in response.text
    assert 'before' not in response.text
    store.close()


def test_message_history_projects_legacy_raw_v3_payload_on_read(tmp_path):
    store = ChatStore(tmp_path / 'legacy-public-response.sqlite3')
    client = TestClient(create_app(
        ReadBackend(), Settings(openai_api_key=None), chat_store=store, v3_planner=object(),
    ))
    cookie = 'JSESSIONID=legacy-public-response'
    headers = {'Cookie': cookie}
    thread_id = client.post('/agent/threads', json={}, headers=headers).json()['threadId']
    store.append_message(
        thread_id, owner_key_from_cookie(cookie), 'ai',
        'ValidationError input_value https://errors.pydantic.dev', name='Serinder AI',
        payload={
            'intent': 'composite_read',
            'answer': 'ValidationError input_value https://errors.pydantic.dev',
            'status': 'completed',
            'threadId': thread_id,
            'data': {'results': [{
                'goalId': 'read', 'tool': 'todo_resolve', 'output': {'candidates': [{
                    'id': 'private-todo-id', 'title': '공개 일정', 'score': 164,
                    'matchReasons': ['title_exact'], 'raw': {'secret': 'SECRET_RAW'},
                }]},
            }]},
            'metadata': {
                'graphVersion': 'v3', 'executionStatus': 'satisfied',
                'runId': 'private-run-id', 'facts': {'private-ref': {}},
                'events': [{'debugTrace': 'SECRET_RAW'}],
                'stepResults': {'private-step': {'id': 'private-todo-id'}},
            },
        },
        message_id='legacy-ai',
    )

    response = client.get(f'/agent/threads/{thread_id}/messages', headers=headers)

    assert response.status_code == 200
    serialized = response.text
    for forbidden in (
        'private-todo-id', 'private-run-id', 'private-ref', 'private-step',
        'SECRET_RAW', 'score', 'matchReasons', 'facts', 'events', 'stepResults',
        'ValidationError', 'input_value', 'errors.pydantic.dev',
    ):
        assert forbidden not in serialized
    assert response.json()[0]['content'] == '이전 작업은 완료됐습니다. 내부 실행 정보는 표시하지 않습니다.'
    payload = response.json()[0]['payload']
    assert payload['data']['results'][0]['output']['candidates'][0]['id'] == 'item-1'
    store.close()


def test_message_history_omits_raw_tool_messages(tmp_path):
    store = ChatStore(tmp_path / 'tool-message-public-response.sqlite3')
    client = TestClient(create_app(
        ReadBackend(), Settings(openai_api_key=None), chat_store=store, v3_planner=object(),
    ))
    cookie = 'JSESSIONID=tool-message-public-response'
    headers = {'Cookie': cookie}
    thread_id = client.post('/agent/threads', json={}, headers=headers).json()['threadId']
    store.append_message(
        thread_id, owner_key_from_cookie(cookie), 'tool',
        '{"id":"private-todo-id","secret":"SECRET_RAW"}',
        payload={'id': 'private-todo-id', 'secret': 'SECRET_RAW'},
        message_id='legacy-tool',
    )

    response = client.get(f'/agent/threads/{thread_id}/messages', headers=headers)

    assert response.status_code == 200
    assert response.json() == []
    assert 'private-todo-id' not in response.text
    assert 'SECRET_RAW' not in response.text
    store.close()


def test_message_history_replaces_malformed_v3_ai_content(tmp_path):
    store = ChatStore(tmp_path / 'malformed-public-response.sqlite3')
    client = TestClient(create_app(
        ReadBackend(), Settings(openai_api_key=None), chat_store=store, v3_planner=object(),
    ))
    cookie = 'JSESSIONID=malformed-public-response'
    headers = {'Cookie': cookie}
    thread_id = client.post('/agent/threads', json={}, headers=headers).json()['threadId']
    store.append_message(
        thread_id, owner_key_from_cookie(cookie), 'ai',
        'private-todo-id SECRET_RAW ValidationError',
        payload={'metadata': {'graphVersion': 'v3'}, 'broken': True},
        message_id='malformed-ai',
    )

    response = client.get(f'/agent/threads/{thread_id}/messages', headers=headers)

    assert response.status_code == 200
    assert response.json()[0]['content'] == '이전 작업 기록을 표시할 수 없습니다.'
    assert response.json()[0]['payload'] is None
    assert 'private-todo-id' not in response.text
    assert 'SECRET_RAW' not in response.text
    assert 'ValidationError' not in response.text
    store.close()
