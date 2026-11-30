"""Opt-in, locally isolated batch-to-worker regression; never contacts a service."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path('/Users/wataru/Desktop/master-research')
FROZEN = Path('/Users/wataru/.codex/worktrees/hestia-opus-formal/master-research')
MODELS = ('us.openai.gpt-6.2-sol', 'us.anthropic.claude-opus-5-5')


@pytest.mark.skipif(os.environ.get('HESTIA_OFFLINE_BATCH_TEST') != '1', reason='requires local frozen inputs and copied runtime')
def test_batch_reaches_worker_and_resumes(tmp_path):
    # Apply an OS-level network deny to the batch and every child independently
    # of the Python mock.  Never run this integration test without that guard.
    sandbox = shutil.which('sandbox-exec')
    if sys.platform != 'darwin' or not sandbox:
        pytest.skip('requires macOS sandbox-exec for fail-closed network isolation')
    offline = [sandbox, '-p', '(version 1) (allow default) (deny network*)']
    checkout = tmp_path / 'checkout'
    subprocess.run(['git', 'clone', '--quiet', '--shared', '--no-checkout', str(ROOT), str(checkout)], check=True)
    subprocess.run(['git', '-C', str(checkout), 'checkout', '--quiet', '--detach', 'cb34db8b1f6ac938ed4f0354508adb167cbc235c'], check=True)
    if sys.platform == 'darwin':
        subprocess.run(['cp', '-cR', str(FROZEN / '.venv'), str(checkout / '.venv')], check=True)
    else:
        shutil.copytree(FROZEN / '.venv', checkout / '.venv', symlinks=True)
    site = checkout / '.venv/lib/python3.12/site-packages'
    for path in site.glob('*.pth'):
        path.unlink()
    # This file lives only in the copied interpreter, including all worker children.
    (site / 'sitecustomize.py').write_text('''\
import json, os, socket, sys
def deny(*args, **kwargs): raise RuntimeError("network disabled in batch test")
socket.socket.connect = socket.socket.connect_ex = socket.socket.sendto = deny
socket.getaddrinfo = deny
if os.environ.get("HESTIA_TEST_LOG"):
    from src.behavior_pattern_mining.llm import client
    class FakeClient:
        def converse(self, **kwargs):
            path = os.environ["HESTIA_TEST_LOG"]
            with open(path, encoding="utf-8") as stream:
                count = sum(1 for _ in stream)
            with open(os.environ["HESTIA_TEST_LOG"], "a", encoding="utf-8") as stream:
                stream.write(kwargs["modelId"] + "\\n")
            if os.environ.get("HESTIA_TEST_UNKNOWN"):
                raise TimeoutError("simulated unknown delivery")
            if os.environ.get("HESTIA_TEST_THROTTLE"):
                from botocore.exceptions import ClientError
                raise ClientError({"Error":{"Code":"ThrottlingException","Message":"mock"},"ResponseMetadata":{"HTTPStatusCode":429}}, "Converse")
            prediction = json.dumps([{"パターン名":"test","ADL系列ラベル":["Meal"],"解釈の根拠":"observed","遷移のパターン":["状態1","状態2"]}], ensure_ascii=False)
            text = "{" if count == 0 else prediction if count == 1 else "[]"
            return {"output":{"message":{"content":[{"reasoningContent":{"reasoningText":{"text":"private mock reasoning"}}},{"text":text}]}},"stopReason":"end_turn","usage":{"inputTokens":1,"outputTokens":2,"totalTokens":3}}
    client.create_bedrock_runtime_client = lambda region: FakeClient()
    if sys.argv[0].endswith("run_hestia_generation.py"):
        from smart_home_sim.experiments import research
        real_extract = research.extract
        count = 0
        def one_condition(*args, **kwargs):
            global count
            count += 1
            if count > 1: raise RuntimeError("test stops after representative condition")
            return real_extract(*args, **kwargs)
        research.extract = one_condition
''', encoding='utf-8')
    inputs = tmp_path / 'hestia_opus_20261130/inputs'
    shutil.copytree(SOURCE / 'output/hestia_opus_20261130/inputs', inputs)
    results = tmp_path / 'hestia_opus_20261130/results'
    release = tmp_path / 'release.json'
    shutil.copyfile(SOURCE / 'artifacts/hestia_opus_20261130/freeze_manifest.json', release)
    python = checkout / '.venv/bin/python'
    env = {k: v for k, v in os.environ.items() if k not in {'BPM_ALLOW_EXTERNAL_API', 'BPM_GENERATION_RELEASE', 'BEDROCK_MODEL_ID'}}
    env.update(PYTHONPATH=f'{checkout}:{checkout}/Hestia/src', PYTHONDONTWRITEBYTECODE='1', AWS_EC2_METADATA_DISABLED='true', BPM_GENERATION_RELEASE=str(release), LLM_PROVIDER='bedrock', AWS_REGION='us-east-2')
    command = offline + [str(python), str(checkout / 'scripts/run_hestia_generation.py'), '--inputs', str(inputs), '--results', str(results)]
    contracts = subprocess.run(command + ['--stage', 'contracts'], env=env, cwd=checkout, text=True, capture_output=True)
    assert contracts.returncode == 0, contracts.stderr
    report = json.loads((results / 'contract_preparation.json').read_text())
    assert (report['contracts'], report['requests'], report['sent']) == (144, 2880, 0)
    for model in MODELS:
        log = tmp_path / f'{model}.log'
        log.touch()
        child_env = {**env, 'BPM_ALLOW_EXTERNAL_API': '1', 'BEDROCK_MODEL_ID': model, 'HESTIA_TEST_LOG': str(log)}
        extract = command + ['--stage', 'extract', '--allow-api', '--model-id', model]
        result = subprocess.run(extract, env=child_env, cwd=checkout, text=True, capture_output=True)
        assert 'test stops after representative condition' in result.stderr, result.stderr
        assert log.read_text().splitlines() == [model] * 20
        records = [json.loads(p.read_text()) for p in results.rglob('*_response.json') if json.loads(p.read_text()).get('generation_identity', {}).get('model_id') == model]
        assert len(records) == 20
        assert sum(r['raw_response'] == '[]' for r in records) == 18
        assert sum(r['raw_response'] == '{' for r in records) == 1
        assert sum(isinstance(json.loads(r['raw_response']), list) and bool(json.loads(r['raw_response'])) for r in records if r['raw_response'] != '{') == 1
        assert all(r['format_processing']['status'] == ('rejected' if r['raw_response'] == '{' else 'accepted') for r in records)
        assert all(r['usage']['stop_reason'] == 'end_turn' for r in records)
        assert all('reasoningContent' in r['usage']['provider_response']['output']['message']['content'][0] for r in records)
        model_root = next(p for p in results.iterdir() if p.is_dir() and any(model == json.loads(q.read_text()).get('generation_identity', {}).get('model_id') for q in p.rglob('*_response.json')))
        request_directory = next(model_root.rglob('requests'))
        contract = json.loads((request_directory.parent / 'generation_contract.json').read_text())
        assert contract['payload']['runtime']['model_name'] == model
        assert Path(contract['payload']['context']['input_preparation']).is_relative_to(inputs)
        assert contract['payload']['formal_release_sha256'] == report['release']
        raw = next(model_root.rglob('llm_mode_records_run2/state_transition_Morning_raw.txt'))
        metrics = raw.with_name('state_transition_Morning_metrics.json')
        original_metrics = metrics.read_bytes()
        raw.unlink()
        metrics.unlink()
        result = subprocess.run(extract, env=child_env, cwd=checkout, text=True, capture_output=True)
        assert 'test stops after representative condition' in result.stderr, result.stderr
        assert log.read_text().splitlines() == [model] * 20
        assert raw.read_text() == '[]' and metrics.read_bytes() == original_metrics

    # An unknown delivery must stop the real worker and remain pending on restart.
    unknown_results = tmp_path / 'hestia_opus_20261130/unknown_results'
    for contract in results.rglob('generation_contract.json'):
        target = unknown_results / contract.relative_to(results)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(contract, target)
    log = tmp_path / 'unknown.log'
    log.touch()
    model = MODELS[0]
    unknown_env = {**env, 'BPM_ALLOW_EXTERNAL_API': '1', 'BEDROCK_MODEL_ID': model,
                   'HESTIA_TEST_LOG': str(log), 'HESTIA_TEST_UNKNOWN': '1'}
    unknown_cmd = offline + [str(python), str(checkout / 'scripts/run_hestia_generation.py'),
                   '--inputs', str(inputs), '--results', str(unknown_results),
                   '--stage', 'extract', '--allow-api', '--model-id', model]
    for _ in range(2):
        result = subprocess.run(unknown_cmd, env=unknown_env, cwd=checkout, text=True, capture_output=True)
        assert result.returncode != 0 and 'research extract failed' in result.stderr
        assert log.read_text().splitlines() == [model]
        assert len(list(unknown_results.rglob('*.pending'))) == 1

    retry_results = tmp_path / 'hestia_opus_20261130/retry_results'
    for contract in results.rglob('generation_contract.json'):
        target = retry_results / contract.relative_to(results)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(contract, target)
    retry_log = tmp_path / 'retry.log'
    retry_log.touch()
    retry_env = {**env, 'BPM_ALLOW_EXTERNAL_API': '1', 'BEDROCK_MODEL_ID': model,
                 'HESTIA_TEST_LOG': str(retry_log), 'HESTIA_TEST_THROTTLE': '1'}
    retry_cmd = offline + [str(python), str(checkout / 'scripts/run_hestia_generation.py'),
                 '--inputs', str(inputs), '--results', str(retry_results),
                 '--stage', 'extract', '--allow-api', '--model-id', model]
    for _ in range(2):
        result = subprocess.run(retry_cmd, env=retry_env, cwd=checkout, text=True, capture_output=True)
        assert result.returncode != 0 and 'research extract failed' in result.stderr
        assert retry_log.read_text().splitlines() == [model, model]
        assert len(list(retry_results.rglob('*_response.json'))) == 2
        assert not list(retry_results.rglob('*.pending'))
