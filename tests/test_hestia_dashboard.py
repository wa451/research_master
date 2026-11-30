"""Generation-only dashboard wiring and durable progress; no services."""
import json
from pathlib import Path
import shutil

import pytest

from app import hestia_formal_generation as hestia


def test_only_releases_matching_current_generation_code_are_shown(tmp_path):
    repo = tmp_path / 'repo'
    release = repo / hestia.WORKSPACE / ('a' * 64)
    source = release / 'source'
    names = ('scripts/run_hestia_generation.py', 'Hestia/src/smart_home_sim/experiments/h1_source.py',
             'Hestia/src/smart_home_sim/experiments/plan.py', 'Hestia/src/smart_home_sim/experiments/research.py',
             'Hestia/src/smart_home_sim/experiments/research_worker.py', 'src/behavior_pattern_mining/generation_release.py',
             'src/behavior_pattern_mining/llm/client.py', 'src/behavior_pattern_mining/llm/formal_generation.py',
             'src/behavior_pattern_mining/llm/pattern_extractor.py', 'src/behavior_pattern_mining/llm/provenance.py')
    original = Path(__file__).resolve().parents[1]
    for name in names:
        for root in (repo, source):
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original / name, target)
    python = source / '.venv/bin/python'
    python.parent.mkdir(parents=True)
    python.touch()
    inputs, results = hestia.paths(release)
    inputs.mkdir(parents=True); results.mkdir(parents=True)
    (inputs / 'preparation_status.json').write_text('{}')
    (release / 'freeze_manifest.json').write_text(json.dumps({'sha256':release.name, 'payload':{'protocol':{'models':list(hestia.MODELS), 'hestia':{'train_days':list(hestia.DAYS), 'n_states':15, 'hamming_threshold':0}}}}))
    (release / 'ready.json').write_text(json.dumps({'release':release.name}))
    (results / 'contract_preparation.json').write_text(json.dumps({'release':release.name, 'contracts':144, 'requests':2880}))
    assert hestia.releases(repo) == [release]
    (source / names[0]).write_text('stale')
    assert hestia.releases(repo) == []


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
    parallel_cmd = hestia.command(release, 'extract', [hestia.MODELS[1]], [14], 16)
    assert parallel_cmd[parallel_cmd.index('--workers') + 1] == '16'
    for models, days, workers in [(['unapproved'], [3], 1), ([hestia.MODELS[0]], [42], 1),
                                  ([hestia.MODELS[0]] * 2, [3], 1), ([hestia.MODELS[0]], [3], 17)]:
        with pytest.raises(ValueError):
            hestia.command(release, 'extract', models, days, workers)


def test_selection_must_match_release(tmp_path, monkeypatch):
    release = tmp_path / 'release'
    release.mkdir()
    manifest = tmp_path / 'selection.json'
    manifest.write_text('{}')
    policy = {'n_states': 15, 'hamming_threshold': 0, 'selection_manifest_sha256': hestia.sha256(manifest),
              'selection_release_sha256': hestia.RELEASE_ID}
    (release / 'freeze_manifest.json').write_text(json.dumps({'payload': {'protocol': {'hestia': policy}}}))
    monkeypatch.setattr(hestia, 'verified_selection', lambda repo: (manifest, 15, 0))
    hestia.check_selection(tmp_path, release)
    monkeypatch.setattr(hestia, 'verified_selection', lambda repo: (manifest, 10, 0))
    with pytest.raises(ValueError, match='評価7'):
        hestia.check_selection(tmp_path, release)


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
    monkeypatch.setattr(hestia, 'check_selection', lambda *args: None)
    hestia.launch(tmp_path, release, [hestia.MODELS[1]], [7], 2)
    assert captured['cmd'][captured['cmd'].index('--model-id') + 1] == hestia.MODELS[1]
    assert '--lock-fd' in captured['cmd'] and captured['descriptors']
    assert captured['env']['BEDROCK_MODEL_ID'] == hestia.MODELS[1]
    assert captured['target'] == results and captured['stop'] == results / '.generation.stop'
    monkeypatch.setenv('BPM_EVALUATION7_OFFLINE', '1')
    with pytest.raises(RuntimeError, match='外部API'):
        hestia.launch(tmp_path, release, [hestia.MODELS[1]], [7], 2)
