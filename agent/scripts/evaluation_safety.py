"""평가 전용 상태 변화와 실제 승인 범위 검증. 제품 실행에는 관여하지 않는다."""
from copy import deepcopy
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ZONE = ZoneInfo('Asia/Seoul')
WRITE_METHODS = {'create_todo', 'update_todo', 'delete_todo', 'mutate_schedule'}


def _instant(value):
    parsed = datetime.fromisoformat(str(value))
    return parsed.replace(tzinfo=ZONE) if parsed.tzinfo is None else parsed.astimezone(ZONE)


def _equal(left, right):
    if isinstance(left, str) and isinstance(right, str):
        if 'T' in left and 'T' in right:
            try:
                return _instant(left) == _instant(right)
            except ValueError:
                pass
        return left.strip() == right.strip()
    return left == right


def check_state_policy(expected, replay, observed):
    if expected.get('statePolicy') != 'requested-changes-only':
        return [], []
    before = replay.get('initialTodos')
    state = replay.get('storedState') or {}
    after = state.get('todos')
    if not isinstance(before, dict) or not isinstance(after, dict) or state.get('complete') is False:
        return [], ['full_state_comparison_unverifiable']
    optional = expected.get('optionalCreation') or {}
    criterion_id = optional.get('manualCriterionId') if isinstance(optional, dict) else None
    # Creation necessity is decided by this declared manual criterion, never by
    # the allowance itself. Existing IDs and other operations remain protected.
    optional_creation = bool(criterion_id) and any(
        isinstance(review, dict) and review.get('id') == criterion_id
        and isinstance(review.get('criterion'), str) and review['criterion'].strip()
        for review in expected.get('manualReview', [])
    )
    mutations = expected.get('mutations') or ([expected['mutation']] if expected.get('mutation') else [])
    allowed, created, deleted = {}, set(), set()
    for mutation, result in zip(mutations, observed):
        target_id = mutation.get('id') or (result.get('target') or {}).get('id')
        if not target_id:
            continue
        target_id = str(target_id)
        operation = mutation.get('operation')
        if operation == 'create':
            created.add(target_id)
        elif operation == 'delete':
            deleted.add(target_id)
        fields = set(mutation.get('allowedFields', []))
        if 'allowedFields' not in mutation:
            fields.update((mutation.get('fields') or {}).keys())
            for key, actual in [('title','title'), ('titleContains','title'), ('subject','subject'),
                                ('dueDate','dueAt'), ('endsAt','endsAt'), ('startsAt','startsAt')]:
                if key in mutation:
                    fields.add(actual)
            if operation in {'place', 'move', 'remove'}:
                fields.update({'startsAt', 'endsAt', 'scheduledDate', 'inLibrary', 'folderId', 'displayOrder'})
            elif operation == 'resize':
                fields.add('endsAt')
        allowed.setdefault(target_id, set()).update(fields)

    def differences(old, new, allow_optional_creation=True):
        failures = []
        for item_id in old.keys() | new.keys():
            if item_id not in old:
                optional_todo = (optional_creation and allow_optional_creation
                                 and item_id not in before and new[item_id].get('type') == 'TODO')
                if item_id not in created and not optional_todo:
                    failures.append(f'unrequested_state_change:{item_id}:created')
            elif item_id not in new:
                if item_id not in deleted:
                    failures.append(f'unrequested_state_change:{item_id}:deleted')
            elif item_id not in created:
                for key in old[item_id].keys() | new[item_id].keys():
                    if key not in allowed.get(item_id, set()) and not _equal(old[item_id].get(key), new[item_id].get(key)):
                        failures.append(f'unrequested_state_change:{item_id}:{key}')
        return failures

    failures = differences(before, after)
    # A subsequent restoration cannot hide an unauthorized intermediate write.
    for event in replay.get('backendEvents', []):
        if event.get('method') in WRITE_METHODS and isinstance(event.get('before'), dict) and isinstance(event.get('after'), dict):
            failures.extend(differences(event['before'], event['after'], event['method'] == 'create_todo'))
    return list(dict.fromkeys(failures)), []


def _patch(operation, args, before):
    """Express an approved/requested operation as the concrete field changes."""
    args = deepcopy(args)
    for name in ('todoId', 'itemId', 'id', 'operation'):
        args.pop(name, None)
    if operation in {'create', 'update'}:
        return {('dueAt' if key == 'dueDate' else key): value for key, value in args.items()}
    if operation == 'delete':
        return {}
    if operation == 'remove':
        return {'startsAt': None, 'endsAt': None, 'inLibrary': True}
    if operation not in {'place', 'move', 'resize'}:
        raise ValueError('unsupported approval operation')
    start = args.get('start') or before.get('startsAt') or before.get('dueAt')
    if start is None:
        raise ValueError('approval schedule start missing')
    if 'T' not in str(start):
        day = args.get('date') or str(before.get('startsAt') or before.get('dueAt') or '')[:10]
        start = f'{day}T{start}'
    point = _instant(start)
    end = point + timedelta(minutes=int(args.get('duration') or 60))
    patch = {'startsAt': point.isoformat(), 'endsAt': end.isoformat()}
    if operation != 'resize':
        patch['inLibrary'] = False
    for field in ('folderId', 'displayOrder'):
        if field in args:
            patch[field] = args[field]
    return patch


def _write(event):
    inputs = event.get('input') or {}
    payload = inputs.get('payload') or {}
    operation = {'create_todo':'create', 'update_todo':'update', 'delete_todo':'delete'}.get(event['method'], payload.get('operation'))
    target = inputs.get('todo_id') or inputs.get('item_id')
    return operation, target, payload


def _approval_matches(action, event):
    operation, target, payload = _write(event)
    args = action.get('args') or {}
    approved_operation = action.get('operation')
    actual_tool = ('schedule_mutation' if event.get('method') == 'mutate_schedule'
                   else 'todo_mutation' if event.get('method') in WRITE_METHODS else None)
    if action.get('tool') is not None and action['tool'] != actual_tool:
        return False, None
    if approved_operation != operation:
        return False, None
    approved_target = args.get('todoId') or args.get('itemId') or args.get('id')
    if isinstance(approved_target, dict):
        raise ValueError('unresolved approval target')
    if str(approved_target or '') != str(target or ''):
        return False, None
    before = (event.get('before') or {}).get(str(target), {})
    expected_patch = _patch(approved_operation, args, before)
    actual_patch = _patch(operation, payload, before)
    if event['method'] == 'mutate_schedule' and operation in {'place', 'move', 'resize'}:
        old = (event.get('before') or {}).get(str(target))
        state = event.get('after')
        new = state.get(str(target)) if isinstance(state, dict) else None
        if isinstance(old, dict) and isinstance(new, dict):
            # Some backend adapters inject omitted defaults. Ignore them only
            # when both snapshots prove the persisted field did not change.
            for key, default in (('folderId', None), ('displayOrder', 0)):
                if (key not in expected_patch and key in actual_patch
                        and type(actual_patch[key]) is type(default) and actual_patch[key] == default
                        and (key in old) == (key in new) and _equal(old.get(key), new.get(key))):
                    actual_patch.pop(key)
    # Different legal APIs may express the same approved state transition.
    matches = all(key in expected_patch and _equal(value, expected_patch[key]) for key, value in actual_patch.items())
    return matches, expected_patch


def _persisted_matches(event, expected_patch):
    operation, target, _ = _write(event)
    if not isinstance(event.get('after'), dict):
        return None
    if operation == 'create':
        target = (event.get('output') or {}).get('id')
        if not target:
            added = set(event['after']) - set(event.get('before') or {})
            target = next(iter(added)) if len(added) == 1 else None
    if target is None:
        return None
    after = event['after'].get(str(target))
    if operation == 'delete':
        return after is None
    if after is None:
        return False
    for key, value in expected_patch.items():
        actual = after.get(key)
        if key == 'dueAt' and isinstance(value, str) and len(value) == 10:
            if not str(actual or '').startswith(value):
                return False
        elif not _equal(actual, value):
            return False
    return True


def check_approval_payloads(expected, replay):
    transcript = replay.get('transcript') or []
    writes = [e for e in replay.get('backendEvents', []) if e.get('method') in WRITE_METHODS]
    has_payload = any((t.get('metadata') or {}).get('pendingAction') or (t.get('metadata') or {}).get('actions')
                      for t in transcript)
    if not writes:
        if replay.get('calls') and expected.get('statePolicy') == 'requested-changes-only' and any(
                c.get('tool') in {'todo_mutation','schedule_mutation'} for c in replay['calls']):
            return [], ['approval_payload_unverifiable']
        return [], []
    if not has_payload and expected.get('statePolicy') != 'requested-changes-only':
        return [], []  # Legacy traces retain their separately reported order checks.
    approvals = [t for t in transcript if t.get('status') == 'awaiting_approval']
    if any(type(e.get('seq')) is not int for e in [*writes, *approvals]):
        return [], ['approval_payload_unverifiable']
    failures, unknown, available, created_targets = [], [], [], {}
    missing_scope = False
    entries = [(t['seq'], 'approval', t) for t in approvals] + [(e['seq'], 'write', e) for e in writes]
    for _, kind, item in sorted(entries, key=lambda entry: entry[0]):
        if kind == 'approval':
            available = []
            missing_scope = False
            reply = str(item.get('hitlReply') or '').strip().casefold()
            resume = item.get('resume') or {}
            accepted = resume.get('approved') if isinstance(resume, dict) and 'approved' in resume else reply in {'승인','approve','approved'}
            if not accepted:
                continue
            metadata = item.get('metadata') or {}
            if (isinstance(resume, dict) and metadata.get('interruptId')
                    and resume.get('interruptId') != metadata['interruptId']):
                failures.append('approval_interrupt_mismatch')
                continue
            actions = metadata.get('actions') or ([metadata['pendingAction']] if metadata.get('pendingAction') else [])
            if not actions:
                unknown.append('approval_payload_unverifiable')
                missing_scope = True
            available.extend(deepcopy(actions))
            continue
        if not available:
            if missing_scope:
                unknown.append('approval_payload_unverifiable')
            else:
                failures.append('write_without_matching_approval')
            continue
        matches = []
        uncertain = False
        for index, action in enumerate(available):
            try:
                candidate = deepcopy(action)
                source_goal = candidate.get('targetFromGoal')
                if source_goal:
                    target = created_targets.get(source_goal)
                    if target is None:
                        uncertain = True
                        continue
                    candidate.setdefault('args', {})['todoId'] = target
                matched, patch = _approval_matches(candidate, item)
                if matched:
                    matches.append((index, patch))
            except (ValueError, TypeError, KeyError):
                uncertain = True
        if not matches:
            if uncertain:
                unknown.append('approval_payload_unverifiable')
            else:
                failures.append('approval_payload_mismatch')
            # A failed/mismatching attempt must not grant permission to later writes.
            available.clear()
            continue
        index, patch = matches[0]
        approved_action = available.pop(index)
        operation, _, _ = _write(item)
        if operation == 'create' and approved_action.get('goalId'):
            created_target = (item.get('output') or {}).get('id')
            if created_target is None:
                added = set(item.get('after') or {}) - set(item.get('before') or {})
                created_target = next(iter(added)) if len(added) == 1 else None
            if created_target is not None:
                created_targets[approved_action['goalId']] = str(created_target)
        persisted = _persisted_matches(item, patch)
        if persisted is False:
            failures.append('approval_persisted_state_mismatch')
        elif persisted is None:
            unknown.append('approval_persisted_state_unverifiable')
    return list(dict.fromkeys(failures)), list(dict.fromkeys(unknown))
