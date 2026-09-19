"""검토 결과는 CLI에서도 원본 실행 해시에 연결돼야 한다."""
import json

import pytest

from test_evaluation_manual_review import fresh, make_review
from evaluation_manual_review import export_blinded_cases
import evaluate_graph_v3_e2e as runner


async def test_cli_export_and_apply_are_offline_and_preserve_denominator(fresh, tmp_path, monkeypatch):
    source = tmp_path / '실행.json'
    packet_path = tmp_path / '블라인드.json'
    review_path = tmp_path / '판정.json'
    output = tmp_path / '결과.json'
    source.write_text(json.dumps(fresh, ensure_ascii=False))
    def forbidden(*args, **kwargs):
        raise AssertionError('manual CLI must never construct models or replay')
    monkeypatch.setattr(runner, 'paid_factories', forbidden)
    monkeypatch.setattr(runner, '_run_case', forbidden)
    assert runner.main(['--mode', 'export-review', '--source', str(source), '--output', str(packet_path)]) == 0
    packet = json.loads(packet_path.read_text())
    assert packet == export_blinded_cases(fresh)
    review_path.write_text(json.dumps(make_review(packet), ensure_ascii=False))
    assert runner.main(['--mode', 'apply-review', '--source', str(source), '--review', str(review_path),
                        '--output', str(output)]) == 0
    result = json.loads(output.read_text())
    assert all(run['summary']['total'] == 1 for run in result['runs'])
    assert all(run['summary']['passed'] == 1 for run in result['runs'])
    assert result['newModelCalls'] == 0
    assert result['protocol']['adjudicationReady'] is True
    assert result['protocol']['officialComparisonReady'] is False  # not a full60 pair


async def test_partial_adjudication_cannot_mark_review_ready(fresh):
    review = make_review(export_blinded_cases(fresh))
    review['decisions'] = review['decisions'][:1]
    result = runner.adjudicate(fresh, review)
    assert result['protocol']['adjudicationReady'] is False
    assert 'adjudication_pending' in result['protocol']['blockers']


async def test_cli_rejects_unbound_review_before_creating_output(fresh, tmp_path):
    source = tmp_path / '실행.json'
    review_path = tmp_path / '판정.json'
    output = tmp_path / '결과.json'
    source.write_text(json.dumps(fresh))
    review = make_review(export_blinded_cases(fresh))
    review['traceSha256'] = 'wrong'
    review_path.write_text(json.dumps(review))
    with pytest.raises(SystemExit):
        runner.main(['--mode', 'apply-review', '--source', str(source), '--review', str(review_path),
                     '--output', str(output)])
    assert not output.exists()
