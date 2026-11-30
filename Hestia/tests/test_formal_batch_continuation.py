"""Exercise verification of durable formal responses with an offline fake transport."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from src.behavior_pattern_mining.generation_release import digest, sha256
from src.behavior_pattern_mining.llm.formal_generation import InvalidGenerationResponse
from src.behavior_pattern_mining.llm.pattern_extractor import (
    build_user_message,
    mode_label_from_path,
)
from src.behavior_pattern_mining.llm.provenance import (
    confirmed_failure,
    recorded_call,
    write_generation_status,
)

from smart_home_sim.experiments.research import _verify_formal_run, _verify_precreated_contract


@pytest.fixture(params=["us.openai.gpt-6.2-sol", "us.anthropic.claude-fable-5"])
def processed_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest):
    bands = ["Morning", "Daytime", "Night", "Midnight"]
    release = {
        "sha256": "fixture",
        "payload": {
            "protocol": {
                "time_bands": bands,
                "run_ids": [1],
                "models": ["us.openai.gpt-6.2-sol", "us.anthropic.claude-fable-5"],
                "completion": {"application_attempt_limit": 2},
            }
        },
    }
    monkeypatch.setattr(
        "src.behavior_pattern_mining.generation_release.active_release", lambda *args: release
    )
    config = SimpleNamespace(
        provider="bedrock",
        model_name=request.param,
        temperature=None,
        region_name="us-east-2",
        max_tokens=8192,
    )
    run = tmp_path / "run"
    networks = run / "analysis/networks"
    networks.mkdir(parents=True)
    table = networks / "states.txt"
    table.write_text("id\tsensor\n状態1\tM1\n状態2\tM2\n")
    preparation = run / "prepared.json"
    preparation.write_text("{}")
    (run / "run.json").write_text(
        json.dumps({"plan": {"n_states": 10, "hamming_threshold": 2, "train_days": 3}})
    )
    (run / "analysis/prompt.md").write_text("{MODE} {JSON_DATA}")
    prompts = {}
    for band in bands:
        mode = networks / f"state_transition_{band}.json"
        mode.write_text(
            json.dumps({"nodes": [{"state_id": "状態1"}, {"state_id": "状態2"}], "edges": []})
        )
        prompts[mode.name] = build_user_message(
            "{MODE} {JSON_DATA}", mode.read_text(), mode_label_from_path(mode)
        )
    context = {
        "K": 10,
        "h": 2,
        "days": 3,
        "allowed_state_ids": ["状態1", "状態2"],
        "state_table": str(table),
        "state_table_sha256": sha256(table),
        "input_preparation": str(preparation),
        "input_preparation_sha256": sha256(preparation),
    }
    runtime = {
        k: getattr(config, k)
        for k in ("provider", "model_name", "temperature", "region_name", "max_tokens")
    }
    payload = {
        "formal_release_sha256": release["sha256"],
        "runtime": runtime,
        "context": context,
        "requests": prompts,
    }
    out = tmp_path / "out"
    out.mkdir()
    (out / "generation_contract.json").write_text(
        json.dumps({"payload": payload, "sha256": digest(payload)})
    )
    observations = []
    for i, band in enumerate(bands):
        name = f"run1_state_transition_{band}_attempt1"

        def fake(_config, _prompt, index=i):
            return ("{" if index == 0 else "[]"), "mock", {}, 0.01

        try:
            recorded_call(config, prompts[f"state_transition_{band}.json"], out, name, fake)
        except InvalidGenerationResponse:
            observations.append(
                {"time_band": band, **confirmed_failure(out, name, release, read_only=True)}
            )
        else:
            observations.append({"time_band": band, "status": "success"})
    write_generation_status(
        out,
        1,
        config.model_name,
        "proposed",
        {"K": 10, "h": 2, "days": 3},
        observations,
        [1],
        bands,
    )
    return out, run, {"n_states": 10, "hamming_threshold": 2, "train_days": 3}, config.model_name


def test_failure_evidence_is_verified(processed_run):
    out, run, plan, model = processed_run
    assert _verify_formal_run(out, run, 1, plan, model) is True


def test_precreated_contract_is_bound_to_prepared_run(processed_run):
    out, run, _plan, model = processed_run
    _verify_precreated_contract(out, run, model)
    (run / "prepared.json").write_text('{"changed": true}')
    with pytest.raises(ValueError, match="pre-created Hestia contract"):
        _verify_precreated_contract(out, run, model)


def test_changed_request_is_rejected(processed_run):
    out, run, plan, model = processed_run
    request = next((out / "requests").glob("run1_state_transition_Morning_attempt1.json"))
    data = json.loads(request.read_text())
    data["payload"]["messages"][0]["content"] = "changed"
    request.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="request"):
        _verify_formal_run(out, run, 1, plan, model)


def test_pending_stops_continuation(processed_run):
    out, run, plan, model = processed_run
    (out / "requests/run1_state_transition_Night.pending").write_text("{}")
    with pytest.raises(RuntimeError, match="pending"):
        _verify_formal_run(out, run, 1, plan, model)


def test_changed_network_stops_continuation(processed_run):
    out, run, plan, model = processed_run
    mode = run / "analysis/networks/state_transition_Morning.json"
    mode.write_text('{"nodes": [], "edges": []}')
    with pytest.raises(ValueError, match="prompt"):
        _verify_formal_run(out, run, 1, plan, model)


def test_provider_stop_does_not_continue(processed_run):
    out, run, plan, model = processed_run
    response = out / "requests/run1_state_transition_Morning_attempt1_response.json"
    data = json.loads(response.read_text())
    data["failure_class"] = "provider_stop"
    response.write_text(json.dumps(data))
    with pytest.raises(RuntimeError, match="not safe to continue"):
        _verify_formal_run(out, run, 1, plan, model)


def test_parent_continues_only_after_verified_worker_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from smart_home_sim.experiments import research

    run = tmp_path / "run"
    run.mkdir()
    (run / "prepared.json").write_text(json.dumps({"research": {"fixture": True}}))
    (run / "run.json").write_text(
        json.dumps(
            {"plan": {"llm_runs": 2, "n_states": 10, "hamming_threshold": 2, "train_days": 3}}
        )
    )
    monkeypatch.setattr(research, "verify_prepared", lambda _: None)
    monkeypatch.setattr(research, "research_provenance", lambda _: {"fixture": True})
    calls = []

    def worker(_action, _run, _root, index, *_args):
        calls.append(index)
        raise research._WorkerReportedIncomplete("fixture")

    monkeypatch.setattr(research, "_worker", worker)
    monkeypatch.setattr(research, "_verify_formal_run", lambda *_args: True)
    with pytest.raises(research.FormalGenerationIncomplete):
        research.extract(run, tmp_path, tmp_path / "artifacts", "model")
    assert calls == [1, 2]


def test_parent_stops_on_unverified_exception(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from smart_home_sim.experiments import research

    run = tmp_path / "run"
    run.mkdir()
    (run / "prepared.json").write_text(json.dumps({"research": {"fixture": True}}))
    (run / "run.json").write_text(
        json.dumps(
            {"plan": {"llm_runs": 2, "n_states": 10, "hamming_threshold": 2, "train_days": 3}}
        )
    )
    monkeypatch.setattr(research, "verify_prepared", lambda _: None)
    monkeypatch.setattr(research, "research_provenance", lambda _: {"fixture": True})
    calls = []

    def worker(_action, _run, _root, index, *_args):
        calls.append(index)
        raise RuntimeError("unknown failure")

    monkeypatch.setattr(research, "_worker", worker)
    with pytest.raises(RuntimeError, match="unknown failure"):
        research.extract(run, tmp_path, tmp_path / "artifacts", "model")
    assert calls == [1]


def test_extract_cli_continues_only_for_confirmed_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from typer.testing import CliRunner

    from smart_home_sim.cli import app
    from smart_home_sim.experiments import cli, research

    runs = [tmp_path / "one", tmp_path / "two"]
    monkeypatch.setattr(cli, "select_runs", lambda *_args: runs)
    monkeypatch.setattr(
        cli,
        "extraction_budget",
        lambda *_args: {
            "model": "model",
            "temperature": None,
            "modes": 4,
            "pending_run_ids": [1],
            "fresh_mode_calls_upper_bound": 4,
            "parse_attempts_upper_bound": 8,
        },
    )
    calls = []

    def extract(run, *_args):
        calls.append(run)
        if run == runs[0]:
            raise research.FormalGenerationIncomplete("verified failure")

    monkeypatch.setattr(cli, "extract_run", extract)
    result = CliRunner().invoke(
        app,
        ["experiment", "extract", str(tmp_path), "--research-root", str(tmp_path), "--allow-api"],
    )
    assert result.exit_code == 2
    assert calls == runs


def test_extract_cli_stops_on_unknown_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from typer.testing import CliRunner

    from smart_home_sim.cli import app
    from smart_home_sim.experiments import cli

    runs = [tmp_path / "one", tmp_path / "two"]
    monkeypatch.setattr(cli, "select_runs", lambda *_args: runs)
    monkeypatch.setattr(
        cli,
        "extraction_budget",
        lambda *_args: {
            "model": "model",
            "temperature": None,
            "modes": 4,
            "pending_run_ids": [1],
            "fresh_mode_calls_upper_bound": 4,
            "parse_attempts_upper_bound": 8,
        },
    )
    calls = []

    def extract(run, *_args):
        calls.append(run)
        raise RuntimeError("unknown failure")

    monkeypatch.setattr(cli, "extract_run", extract)
    result = CliRunner().invoke(
        app,
        ["experiment", "extract", str(tmp_path), "--research-root", str(tmp_path), "--allow-api"],
    )
    assert result.exit_code != 0
    assert calls == [runs[0]]


@pytest.mark.parametrize("retain_metrics", [True, False])
def test_parent_recovers_missing_completed_raw_before_marker_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, retain_metrics: bool
):
    from smart_home_sim.experiments import research

    run = tmp_path / "run"
    run.mkdir()
    (run / "prepared.json").write_text(json.dumps({"research": {"fixture": True}}))
    (run / "run.json").write_text(
        json.dumps(
            {"plan": {"llm_runs": 1, "n_states": 10, "hamming_threshold": 2, "train_days": 3}}
        )
    )
    artifact = tmp_path / "artifacts"
    prediction = artifact / "predictions/llm"
    checkpoint = prediction / "llm_mode_records_run1"
    checkpoint.mkdir(parents=True)
    result = prediction / "llm_sequences_modes_10_2_3days_1.json"
    result.write_text("[]")
    raw = checkpoint / "state_transition_Morning_raw.txt"
    raw.write_text("[]")
    metrics = checkpoint / "state_transition_Morning_metrics.json"
    metrics.write_text('{"executed_at":"original"}')
    files = {str(p.relative_to(artifact)): research.file_hash(p) for p in (result, raw, metrics)}
    write = {"files": files}
    if retain_metrics:
        write["recoverable_metrics"] = {str(metrics.relative_to(artifact)): metrics.read_text()}
    (prediction / "complete_1.json").write_text(json.dumps(write))
    (prediction / "request.json").write_text(
        json.dumps(
            {"prepared_sha256": research.file_hash(run / "prepared.json"), "model_id": "model"}
        )
    )
    raw.unlink()
    metrics.unlink()
    monkeypatch.setattr(research, "verify_prepared", lambda _: None)
    monkeypatch.setattr(research, "research_provenance", lambda _: {"fixture": True})
    monkeypatch.setattr(research, "formal_release_sha", lambda: "release")
    verified = []
    monkeypatch.setattr(
        research, "_verify_formal_run", lambda *_args: verified.append(True) or False
    )
    calls = []

    def worker(*_args):
        calls.append(True)
        raw.write_text("[]")

    monkeypatch.setattr(research, "_worker", worker)
    if not retain_metrics:
        with pytest.raises(ValueError, match="original metrics cannot be reconstructed"):
            research.extract(run, tmp_path, artifact, "model")
        assert not raw.exists() and not metrics.exists() and not calls
        return
    research.extract(run, tmp_path, artifact, "model")
    assert raw.read_text() == "[]"
    assert metrics.read_text() == '{"executed_at":"original"}'
    assert len(calls) == 1 and len(verified) >= 2
