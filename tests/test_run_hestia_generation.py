"""Offline contract-grid orchestration; no scoring or network."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from scripts import run_hestia_generation as script


@pytest.fixture
def prepared_grid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    namespace = "hestia_test"
    inputs = tmp_path / namespace / "inputs"
    results = tmp_path / namespace / "results"
    inputs.mkdir(parents=True)
    h1 = tmp_path / "h1"
    h1.mkdir()
    (h1 / "full_worker.json").write_text(json.dumps({"plan": {}}))
    conditions = [SimpleNamespace(id=f"condition_{n}") for n in range(6)]
    plan = SimpleNamespace(
        conditions=conditions, seeds=[11, 22, 33], model_dump=lambda **_: {}
    )
    policy = {"train_days": [3, 7, 14, 28], "llm_runs": 5, "n_states": 10, "hamming_threshold": 2}
    protocol = {
        "protocol_id": namespace,
        "hestia": policy,
        "models": ["us.openai.gpt-6.2-sol", "us.anthropic.claude-fable-5"],
        "time_bands": ["Morning", "Daytime", "Night", "Midnight"],
        "approval_status": "pending_model_approval",
        "runtime": {
            "provider": "bedrock",
            "temperature": None,
            "region_name": "us-east-2",
            "max_tokens": 8192,
        },
    }
    release = {"sha256": "fixture", "payload": {"protocol": protocol}}
    paths = []
    for days in policy["train_days"]:
        for condition in conditions:
            for seed in plan.seeds:
                rel = (
                    Path("windows")
                    / f"train_{days}d"
                    / "runs"
                    / condition.id
                    / f"seed_{seed}"
                )
                paths.append(str(rel))
                run = inputs / rel
                networks = run / "analysis/networks"
                networks.mkdir(parents=True)
                (run / "run.json").write_text(
                    json.dumps(
                        {
                            "plan": {
                                "train_days": days,
                                "n_states": 10,
                                "hamming_threshold": 2,
                            }
                        }
                    )
                )
                (run / "prepared.json").write_text("{}")
                (run / "analysis/prompt.md").write_text("{MODE} {JSON_DATA}")
                (networks / "states.txt").write_text(
                    "id\tsensor\n状態1\tM1\n状態2\tM2\n"
                )
                for band in protocol["time_bands"]:
                    (networks / f"state_transition_{band}.json").write_text(
                        json.dumps(
                            {
                                "nodes": [{"state_id": "状態1"}, {"state_id": "状態2"}],
                                "edges": [],
                            }
                        )
                    )
    (inputs / "preparation_status.json").write_text(
        json.dumps(
            {
                "release": "fixture",
                "complete": True,
                "h1_root": str(h1),
                "completed": paths,
            }
        )
    )
    monkeypatch.delenv("BPM_ALLOW_EXTERNAL_API", raising=False)
    return inputs, results, plan, release


def test_contract_grid_without_api(prepared_grid, monkeypatch, tmp_path, capsys):
    inputs, results, plan, release = prepared_grid
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run",
            "--stage",
            "contracts",
            "--inputs",
            str(inputs),
            "--results",
            str(results),
        ],
    )
    with (
        patch(
            "src.behavior_pattern_mining.generation_release.active_release",
            return_value=release,
        ),
        patch(
            "smart_home_sim.experiments.plan.ExperimentPlan.model_validate",
            return_value=plan,
        ),
        patch(
            "src.behavior_pattern_mining.evaluation.evaluation9_formal.validate_plan"
        ),
        patch("smart_home_sim.experiments.research.verify_prepared"),
    ):
        script.main()
        script.main()
        monkeypatch.setattr(sys, 'argv', ['run', '--stage', 'verify', '--inputs', str(inputs), '--results', str(results)])
        script.main()
    report = json.loads((results / "contract_preparation.json").read_text())
    assert (report["contracts"], report["requests"], report["sent"]) == (144, 2880, 0)
    assert len(list(results.rglob("generation_contract.json"))) == 144
    assert not list(results.rglob("*.pending")) and not list(
        results.rglob("*_response.json")
    )
    from scripts import estimate_hestia_generation_cost

    rates = tmp_path / "rates.json"
    rates.write_text(
        json.dumps(
            {
                "us.openai.gpt-6.2-sol": {
                    "input": 1,
                    "output": 2,
                    "threshold": 1,
                    "high_input": 3,
                    "high_output": 4,
                }
            }
        )
    )
    capsys.readouterr()
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "estimate",
            "--report",
            str(results / "contract_preparation.json"),
            "--rates-json",
            str(rates),
        ],
    )
    estimate_hestia_generation_cost.main()
    cost = json.loads(capsys.readouterr().out)
    sol = next(
        item
        for item in cost["groups"]
        if item["model"] == "us.openai.gpt-6.2-sol" and item["dimension"] == "all"
    )
    fable = next(
        item
        for item in cost["groups"]
        if item["model"] == "us.anthropic.claude-fable-5" and item["dimension"] == "all"
    )
    assert sol["requests"] == fable["requests"] == 1440
    expected = (sol["input_tokens"] * 3 + sol["normal_output_tokens"] * 4) / 1_000_000
    assert sol["scenarios_usd"]["normal_one"] == pytest.approx(expected)
    assert fable["rates"] is None and "scenarios_usd" not in fable


def test_missing_run_rejected_before_contract_creation(prepared_grid, monkeypatch):
    inputs, results, plan, release = prepared_grid
    next(inputs.rglob("run.json")).unlink()
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run",
            "--stage",
            "contracts",
            "--inputs",
            str(inputs),
            "--results",
            str(results),
        ],
    )
    with (
        patch(
            "src.behavior_pattern_mining.generation_release.active_release",
            return_value=release,
        ),
        patch(
            "smart_home_sim.experiments.plan.ExperimentPlan.model_validate",
            return_value=plan,
        ),
        patch(
            "src.behavior_pattern_mining.evaluation.evaluation9_formal.validate_plan"
        ),
        patch("smart_home_sim.experiments.research.verify_prepared"),
        pytest.raises(ValueError, match="missing or unexpected"),
    ):
        script.main()
    assert not results.exists()


def test_candidate_release_never_starts_extraction(prepared_grid, monkeypatch):
    inputs, results, plan, release = prepared_grid
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run",
            "--stage",
            "extract",
            "--inputs",
            str(inputs),
            "--results",
            str(results),
            "--model-id",
            "us.openai.gpt-6.2-sol",
        ],
    )
    with (
        patch(
            "src.behavior_pattern_mining.generation_release.active_release",
            return_value=release,
        ),
        patch(
            "smart_home_sim.experiments.plan.ExperimentPlan.model_validate",
            return_value=plan,
        ),
        patch(
            "src.behavior_pattern_mining.evaluation.evaluation9_formal.validate_plan"
        ),
        patch("smart_home_sim.experiments.research.extract") as extract,
        pytest.raises(ValueError, match="candidate release requires model approval"),
    ):
        script.main()
    extract.assert_not_called()
    assert not results.exists()

@pytest.mark.parametrize("model", ["us.openai.gpt-6.2-sol", "us.anthropic.claude-opus-5-5"])
def test_approved_batch_without_api_permission_never_extracts(prepared_grid, monkeypatch, model):
    inputs, results, plan, release = prepared_grid
    release["payload"]["protocol"]["approval_status"] = "approved_models_generation_not_authorized"
    release["payload"]["protocol"]["models"] = ["us.openai.gpt-6.2-sol", "us.anthropic.claude-opus-5-5"]
    monkeypatch.delenv("BPM_ALLOW_EXTERNAL_API", raising=False)
    monkeypatch.setattr(sys, "argv", ["run", "--stage", "extract", "--allow-api", "--inputs", str(inputs), "--results", str(results), "--model-id", model])
    with (patch("src.behavior_pattern_mining.generation_release.active_release", return_value=release),
          patch("smart_home_sim.experiments.plan.ExperimentPlan.model_validate", return_value=plan),
          patch("src.behavior_pattern_mining.evaluation.evaluation9_formal.validate_plan"),
          patch("smart_home_sim.experiments.research.extract") as extract,
          pytest.raises(ValueError, match="explicit API authorization")):
        script.main()
    extract.assert_not_called()
    assert not results.exists()


@pytest.mark.parametrize(('workers', 'days', 'expected'), [(1, ['3'], 36), (2, [], 144)])
def test_batch_parallel_models_and_incomplete_condition(prepared_grid, monkeypatch, workers, days, expected):
    import threading
    import time
    from smart_home_sim.experiments.research import FormalGenerationIncomplete

    inputs, results, plan, release = prepared_grid
    protocol = release['payload']['protocol']
    protocol['approval_status'] = 'approved_models_generation_not_authorized'
    protocol['models'] = ['us.openai.gpt-6.2-sol', 'us.anthropic.claude-opus-5-5']
    common = ['run', '--inputs', str(inputs), '--results', str(results)]
    active = 0
    maximum = 0
    calls = []
    mutex = threading.Lock()

    def fake_extract(run, root, target, model, stop):
        nonlocal active, maximum
        with mutex:
            active += 1
            maximum = max(maximum, active)
            calls.append((run, target, model))
            first = len(calls) == 1
        time.sleep(0.005)
        with mutex:
            active -= 1
        if first:
            raise FormalGenerationIncomplete('saved invalid response')

    with (patch('src.behavior_pattern_mining.generation_release.active_release', return_value=release),
          patch('smart_home_sim.experiments.plan.ExperimentPlan.model_validate', return_value=plan),
          patch('src.behavior_pattern_mining.evaluation.evaluation9_formal.validate_plan'),
          patch('smart_home_sim.experiments.research.verify_prepared')):
        monkeypatch.setattr(sys, 'argv', common + ['--stage', 'contracts'])
        script.main()
        monkeypatch.setenv('BPM_ALLOW_EXTERNAL_API', '1')
        monkeypatch.setattr(sys, 'argv', common + ['--stage', 'extract', '--allow-api', '--all-models', '--workers', str(workers)] + (['--train-days'] + days if days else []))
        with patch('smart_home_sim.experiments.research.extract', side_effect=fake_extract), pytest.raises(RuntimeError, match='1 incomplete'):
            script.main()
    status = json.loads((results / 'generation_batch_status.json').read_text())
    assert maximum == workers and len(calls) == expected
    assert {model for _, _, model in calls} == set(protocol['models'])
    assert len({target for _, target, _ in calls}) == expected
    assert not status['generation_complete'] and len(status['incomplete']) == 1 and status['workers'] == workers
    assert status['days'] == ([3] if days else [3, 7, 14, 28])


def test_batch_stops_assigning_after_fatal(prepared_grid, monkeypatch):
    import threading
    import time

    inputs, results, plan, release = prepared_grid
    model = release['payload']['protocol']['models'][0]
    release['payload']['protocol']['approval_status'] = 'approved_models_generation_not_authorized'
    common = ['run', '--inputs', str(inputs), '--results', str(results)]
    both_started = threading.Barrier(2, timeout=5)
    calls = []
    mutex = threading.Lock()

    def fake_extract(run, root, target, model_id, stop):
        with mutex:
            calls.append(run)
            first = len(calls) == 1
        both_started.wait()
        if first:
            raise RuntimeError('fatal worker')
        deadline = time.monotonic() + 5
        while not stop.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        assert stop.exists()

    with (patch('src.behavior_pattern_mining.generation_release.active_release', return_value=release),
          patch('smart_home_sim.experiments.plan.ExperimentPlan.model_validate', return_value=plan),
          patch('src.behavior_pattern_mining.evaluation.evaluation9_formal.validate_plan'),
          patch('smart_home_sim.experiments.research.verify_prepared')):
        monkeypatch.setattr(sys, 'argv', common + ['--stage', 'contracts'])
        script.main()
        monkeypatch.setenv('BPM_ALLOW_EXTERNAL_API', '1')
        monkeypatch.setenv('BEDROCK_MODEL_ID', model)
        monkeypatch.setattr(sys, 'argv', common + ['--stage', 'extract', '--allow-api', '--model-id', model, '--workers', '2'])
        with patch('smart_home_sim.experiments.research.extract', side_effect=fake_extract), pytest.raises(RuntimeError, match='fatal worker'):
            script.main()
    status = json.loads((results / 'generation_batch_status.json').read_text())
    assert len(calls) == 2 and status['state'] == 'failed' and len(status['completed']) == 1


def test_batch_rejects_unresolved_pending_before_any_worker(prepared_grid, monkeypatch):
    inputs, results, plan, release = prepared_grid
    model = release['payload']['protocol']['models'][0]
    release['payload']['protocol']['approval_status'] = 'approved_models_generation_not_authorized'
    common = ['run', '--inputs', str(inputs), '--results', str(results)]
    with (patch('src.behavior_pattern_mining.generation_release.active_release', return_value=release),
          patch('smart_home_sim.experiments.plan.ExperimentPlan.model_validate', return_value=plan),
          patch('src.behavior_pattern_mining.evaluation.evaluation9_formal.validate_plan'),
          patch('smart_home_sim.experiments.research.verify_prepared')):
        monkeypatch.setattr(sys, 'argv', common + ['--stage', 'contracts'])
        script.main()
        contracts = sorted((results / 'gpt-6.2-sol').rglob('generation_contract.json'))
        requests = contracts[-1].parent / 'requests'
        requests.mkdir()
        (requests / 'test.pending').write_text(json.dumps({'request': 'test_attempt1'}))
        monkeypatch.setenv('BPM_ALLOW_EXTERNAL_API', '1')
        monkeypatch.setenv('BEDROCK_MODEL_ID', model)
        monkeypatch.setattr(sys, 'argv', common + ['--stage', 'extract', '--allow-api', '--model-id', model, '--workers', '2'])
        with patch('smart_home_sim.experiments.research.extract') as extract, pytest.raises(RuntimeError, match='unresolved pending'):
            script.main()
        extract.assert_not_called()


def test_status_write_failure_stops_active_worker(prepared_grid, monkeypatch):
    import time

    inputs, results, plan, release = prepared_grid
    model = release['payload']['protocol']['models'][0]
    release['payload']['protocol']['approval_status'] = 'approved_models_generation_not_authorized'
    common = ['run', '--inputs', str(inputs), '--results', str(results)]
    observed = []
    def fake_extract(run, root, target, model_id, stop):
        deadline = time.monotonic() + 5
        while not stop.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        observed.append(stop.exists())
    with (patch('src.behavior_pattern_mining.generation_release.active_release', return_value=release),
          patch('smart_home_sim.experiments.plan.ExperimentPlan.model_validate', return_value=plan),
          patch('src.behavior_pattern_mining.evaluation.evaluation9_formal.validate_plan'),
          patch('smart_home_sim.experiments.research.verify_prepared')):
        monkeypatch.setattr(sys, 'argv', common + ['--stage', 'contracts'])
        script.main()
        monkeypatch.setenv('BPM_ALLOW_EXTERNAL_API', '1')
        monkeypatch.setenv('BEDROCK_MODEL_ID', model)
        monkeypatch.setattr(sys, 'argv', common + ['--stage', 'extract', '--allow-api', '--model-id', model])
        with (patch('smart_home_sim.experiments.research.extract', side_effect=fake_extract),
              patch('src.behavior_pattern_mining.generation_release.atomic_write_text', side_effect=OSError('status write failed')),
              pytest.raises(OSError, match='status write failed')):
            script.main()
    assert observed == [True]
