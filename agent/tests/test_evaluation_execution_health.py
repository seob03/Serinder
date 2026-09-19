"""외부 실행 오류를 모델 정확도 비교 가능으로 오인하지 않는다."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import evaluate_graph_v3_e2e as runner


def full_pair():
    cases = [{'id': f'DC{i:02d}'} for i in range(1, 61)]
    return {
        'contract': {'cases': cases}, 'runState': 'complete',
        'codeSnapshotBefore': {'frozen': True}, 'codeSnapshotAfter': {'frozen': True},
        'runs': [{'version': version, 'repeat': 1,
                  'results': [dict(caseId=case['id'], actorCalls=[], runnerError=None) for case in cases]}
                 for version in ('v2', 'v3')],
    }


@pytest.mark.parametrize('error_type', ['RateLimitError', 'APIConnectionError', 'APITimeoutError', 'AuthenticationError'])
@pytest.mark.parametrize('boundary', ['actorCalls', 'modelCalls'])
def test_provider_failure_blocks_comparison_even_after_complete_review(error_type, boundary):
    source = full_pair()
    source['runs'][1]['results'][20][boundary] = [
        {'status': 'error', 'errorType': error_type, 'method': 'next_action'}]
    before = deepcopy(source)
    result = runner._protocol(source, official=True, adjudication_ready=True)
    assert result['executionComplete'] is True
    assert result['adjudicationReady'] is True
    assert result['officialComparisonReady'] is False
    assert 'provider_execution_error_observed' in result['blockers']
    assert source == before


def test_unclassified_runner_exception_blocks_comparison_without_waiving_failures():
    source = full_pair()
    source['runs'][0]['results'][5]['runnerError'] = 'runner_error:ValueError'
    before = deepcopy(source)
    result = runner._protocol(source, official=True, adjudication_ready=True)
    assert result['officialComparisonReady'] is False
    assert 'unclassified_runner_exception_observed' in result['blockers']
    assert source == before


@pytest.mark.parametrize('error_type', [None, 'ValidationError'])
def test_clean_run_and_model_schema_failure_remain_valid_comparison_observations(error_type):
    source = full_pair()
    if error_type:
        source['runs'][1]['results'][0]['actorCalls'] = [
            {'status': 'error', 'errorType': error_type, 'method': 'goals'}]
    result = runner._protocol(source, official=True, adjudication_ready=True)
    assert result['officialComparisonReady'] is True
