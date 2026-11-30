"""Generation-only dashboard wiring and durable progress; no services."""
import json

import pytest

from app import hestia_formal_generation as hestia


def test_commands_bound_to_fixed_models_and_days(tmp_path, monkeypatch):
    release = tmp_path / 'release'
    monkeypatch.setenv('BPM_ALLOW_EXTERNAL_API', '1')
    assert 'BPM_ALLOW_EXTERNAL_API' not in hestia.environment(release)
    assert hestia.environment(release, send=True)['BPM_ALLOW_EXTERNAL_API'] == '1'
    assert '--allow-api' not in hestia.command(release, 'verify')
    cmd = hestia.command(release, 'extract', hestia.MODELS, [3, 14], 2)
    assert '--all-models' in cmd and cmd[cmd.index('--workers') + 1] == '2'
    assert cmd[cmd.index('--train-days') + 1:cmd.index('--all-models')] == ['3', '14']
    assert all('evaluate' not in arg for arg in cmd)
    for models, days, workers in [(['unapproved'], [3], 1), ([hestia.MODELS[0]], [42], 1),
                                  ([hestia.MODELS[0]] * 2, [3], 1), ([hestia.MODELS[0]], [3], 5)]:
        with pytest.raises(ValueError):
            hestia.command(release, 'extract', models, days, workers)


def test_progress_reads_durable_records(tmp_path):
    root = tmp_path / 'gpt-6.2-sol/windows/train_3d/runs/c/seed_11/predictions/llm/requests'
    root.mkdir(parents=True)
    (root / 'a_response.json').write_text(json.dumps({'status': 'response_received', 'format_processing': {'status': 'accepted'}}))
    (root / 'b_response.json').write_text(json.dumps({'status': 'response_received', 'format_processing': {'status': 'rejected'}}))
    (root / 'c_response.json').write_text(json.dumps({'status': 'service_error'}))
    (root / 'd.pending').write_text('{}')
    for name in ('a', 'b', 'c', 'd'):
        (root / f'{name}_attempt1.json').write_text('{}')
    assert hestia.progress(tmp_path, [hestia.MODELS[0]], [3]) == {
        'success': 1, 'failed': 1, 'pending': 1, 'attempts': 4, 'transport_errors': 1}
    assert hestia.progress(tmp_path, [hestia.MODELS[1]], [3])['attempts'] == 0


def test_launch_hands_off_result_lock_and_fixed_target(tmp_path, monkeypatch):
    release = tmp_path / 'release'
    _, results = hestia.paths(release)
    results.mkdir(parents=True)
    captured = {}
    monkeypatch.delenv('BPM_EVALUATION7_OFFLINE', raising=False)
    def fake_launch(repo, cmd, **kwargs):
        captured.update(cmd=cmd, **kwargs)
    monkeypatch.setattr(hestia, 'launch_tracked', fake_launch)
    hestia.launch(tmp_path, release, [hestia.MODELS[1]], [7], 2)
    assert captured['cmd'][captured['cmd'].index('--model-id') + 1] == hestia.MODELS[1]
    assert '--lock-fd' in captured['cmd'] and captured['descriptors']
    assert captured['env']['BEDROCK_MODEL_ID'] == hestia.MODELS[1]
    assert captured['target'] == results and captured['stop'] == results / '.generation.stop'
    monkeypatch.setenv('BPM_EVALUATION7_OFFLINE', '1')
    with pytest.raises(RuntimeError, match='外部API'):
        hestia.launch(tmp_path, release, [hestia.MODELS[1]], [7], 2)
