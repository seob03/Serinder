"""Scoped free-text interpretation. Approval and entity IDs stay code-owned."""
from copy import deepcopy
import re

from .input_values import InputValueError, normalize_duration_minutes


def _looks_like_time_correction(text: str) -> bool:
    correction = re.search(r'(?:아니|바꿔|변경|정정|말고|이야|있어|잡아|추가|옮겨)', text)
    temporal = re.search(r'(?:오늘|내일|모레|오전|오후|\d{1,2}\s*시)', text)
    return bool(correction and temporal)


async def interpret_reply(planner, reply, pending, run):
    if 'text' not in reply:
        return reply
    text = reply['text']
    if not isinstance(text, str) or not text.strip():
        raise ValueError('답변을 입력해 주세요.')
    if set(reply) - {'text', 'interruptId'}:
        raise ValueError('자연어와 구조화 답변을 함께 보낼 수 없습니다.')
    if pending['kind'] == 'selection' and text.strip().isdigit():
        return {'interruptId': pending['id'], 'selection': int(text.strip())}
    if pending['kind'] == 'fields' and 'duration' in pending.get('fields', []):
        try:
            duration = normalize_duration_minutes(text)
        except InputValueError:
            pass
        else:
            return {'interruptId': pending['id'], 'fields': {'duration': duration}}
    if run['llm_calls'] >= 16:
        raise ValueError('model call limit')
    run['llm_calls'] += 1
    result = await planner.interpret(text, deepcopy(pending), deepcopy(run))
    mode = result.get('mode')
    if mode == 'cancel':
        return {'interruptId': pending['id'], 'cancel': True}
    if mode == 'intent_change':
        # Use what the user actually said, never a new instruction invented by
        # the interpreter. The goal planner handles this explicit change.
        return {'interruptId': pending['id'], 'intentChange': text}
    if mode == 'fields' and pending['kind'] == 'fields' and _looks_like_time_correction(text):
        return {'interruptId': pending['id'], 'intentChange': text}
    if mode == 'fields' and pending['kind'] == 'fields':
        return {'interruptId': pending['id'], 'fields': result.get('fields')}
    raise ValueError('표시된 선택/승인 버튼을 사용하거나 요청한 값을 답해 주세요.')
