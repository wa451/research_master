"""Exercise concurrent real workers in a network-denied temporary release."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from test_hestia_batch_offline_integration import FROZEN, MODELS, ROOT, SOURCE


@pytest.mark.skipif(os.environ.get('HESTIA_OFFLINE_BATCH_TEST') != '1', reason='requires local frozen inputs and copied runtime')
def test_concurrent_workers_save_and_resume(tmp_path):
    sandbox = shutil.which('sandbox-exec')
    if sys.platform != 'darwin' or not sandbox:
        pytest.skip('requires macOS sandbox-exec for fail-closed network isolation')
    offline = [sandbox, '-p', '(version 1) (allow default) (deny network*)']
    checkout = tmp_path / 'checkout'
    subprocess.run(['git', 'clone', '--quiet', '--shared', str(ROOT), str(checkout)], check=True)
    for name in ('scripts/run_hestia_generation.py', 'Hestia/src/smart_home_sim/experiments/research.py',
                 'Hestia/src/smart_home_sim/experiments/research_worker.py'):
        shutil.copyfile(ROOT / name, checkout / name)
    subprocess.run(['cp', '-cR', str(FROZEN / '.venv'), str(checkout / '.venv')], check=True)
    site = checkout / '.venv/lib/python3.12/site-packages'
    for path in site.glob('*.pth'):
        path.unlink()
    (site / 'sitecustomize.py').write_text('''\
import json, os, socket, time
def deny(*args, **kwargs): raise RuntimeError("network disabled in integration test")
socket.socket.connect = socket.socket.connect_ex = socket.socket.sendto = deny
socket.getaddrinfo = deny
if os.environ.get("HESTIA_TEST_LOG"):
    from src.behavior_pattern_mining.llm import client
    class FakeClient:
        def converse(self, **kwargs):
            with open(os.environ["HESTIA_TEST_LOG"], "a", encoding="utf-8") as stream:
                stream.write(json.dumps({"event":"start","model":kwargs["modelId"]})+"\\n")
            time.sleep(5)
            with open(os.environ["HESTIA_TEST_LOG"], "a", encoding="utf-8") as stream:
                stream.write(json.dumps({"event":"end","model":kwargs["modelId"]})+"\\n")
            return {"output":{"message":{"content":[{"text":"[]"}]}},"stopReason":"end_turn","usage":{"inputTokens":1,"outputTokens":1,"totalTokens":2}}
    client.create_bedrock_runtime_client = lambda region: FakeClient()
''', encoding='utf-8')
    inputs = tmp_path / 'hestia_opus_20261130/inputs'
    shutil.copytree(SOURCE / 'output/hestia_opus_20261130/inputs', inputs)
    results = tmp_path / 'hestia_opus_20261130/results'
    release = tmp_path / 'release.json'
    python = checkout / '.venv/bin/python'
    env = {k: v for k, v in os.environ.items() if not k.startswith(('BPM_', 'BEDROCK_', 'PYTHON'))}
    env.update(PYTHONPATH=f'{checkout}:{checkout}/Hestia/src', PYTHONDONTWRITEBYTECODE='1', AWS_EC2_METADATA_DISABLED='true', LLM_PROVIDER='bedrock', AWS_REGION='us-east-2')
    # Test-only copy: rebind fixture metadata to a snapshot of the test tree.
    setup = '''\
import json, sys
from pathlib import Path
from src.behavior_pattern_mining.generation_release import snapshot_manifest
from smart_home_sim.experiments.research import research_provenance
root=Path.cwd(); inputs=Path(sys.argv[1]); release=Path(sys.argv[2])
record=snapshot_manifest(root,"configs/hestia_opus_20261130.json","isolated-test")
release.write_text(json.dumps(record)); digest=record["sha256"]
provenance=research_provenance(root)
for generated in inputs.rglob("generated.json"):
    data=json.loads(generated.read_text()); data["formal_release_sha256"]=digest; generated.write_text(json.dumps(data))
    prepared=generated.with_name("prepared.json"); data=json.loads(prepared.read_text()); data["formal_release_sha256"]=digest; data["research"]=provenance; prepared.write_text(json.dumps(data))
status=inputs/"preparation_status.json"; data=json.loads(status.read_text()); data["release"]=digest; status.write_text(json.dumps(data))
'''
    subprocess.run(offline + [str(python), '-c', setup, str(inputs), str(release)], env=env, cwd=checkout, check=True, capture_output=True, text=True)
    env['BPM_GENERATION_RELEASE'] = str(release)
    cmd = offline + [str(python), str(checkout / 'scripts/run_hestia_generation.py'), '--inputs', str(inputs), '--results', str(results)]
    result = subprocess.run(cmd + ['--stage', 'contracts'], env=env, cwd=checkout, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    log = tmp_path / 'mock.log'
    log.touch()
    child_env = {**env, 'BPM_ALLOW_EXTERNAL_API':'1', 'HESTIA_TEST_LOG':str(log)}
    extract = cmd + ['--stage','extract','--allow-api','--all-models','--workers','2']
    saved = {}
    for iteration in range(2):
        before = len(log.read_text().splitlines())
        process = subprocess.Popen(extract, env=child_env, cwd=checkout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = time.monotonic() + 180
        while len(log.read_text().splitlines()) < before + 2 and process.poll() is None and time.monotonic() < deadline:
            time.sleep(.1)
        lines = [json.loads(line) for line in log.read_text().splitlines()[before:]]
        assert len(lines) >= 2 and lines[0]['event'] == lines[1]['event'] == 'start'
        if iteration == 0:
            assert {lines[0]['model'], lines[1]['model']} == set(MODELS)
            duplicate = subprocess.run(extract, env=child_env, cwd=checkout, capture_output=True, text=True, timeout=30)
            assert duplicate.returncode != 0 and 'BlockingIOError' in duplicate.stderr
        (results / '.generation.stop').touch()
        _, stderr = process.communicate(timeout=60)
        assert process.returncode == 0, stderr
        status = json.loads((results / 'generation_batch_status.json').read_text())
        assert status['state'] == 'cancelled'
        responses = {str(p.relative_to(results)): p.read_bytes() for p in results.rglob('*_response.json')}
        assert len(responses) >= 2 * (iteration + 1)
        assert all(responses[path] == data for path, data in saved.items())
        assert all(path.endswith('_attempt1_response.json') for path in responses)
        saved = responses
