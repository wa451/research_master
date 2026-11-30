"""Isolate external dependencies, API execution, and resumable provenance."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from smart_home_sim.experiments.artifacts import (
    file_hash,
    formal_release_sha,
    read_json,
    tree_hashes,
    verify_files,
    write_json,
)
from smart_home_sim.experiments.metrics import parse_predictions


class FormalGenerationIncomplete(RuntimeError):
    """A formal run finished processing but retained one or more rejected responses."""


class _WorkerReportedIncomplete(RuntimeError):
    """Worker signalled an incomplete result; the parent must verify it."""


def _verify_formal_run(directory: Path, run: Path, run_id: int, plan: dict, model_id: str) -> bool:
    """Verify one worker's durable records before accepting its incomplete exit."""
    from src.behavior_pattern_mining.generation_release import active_release, digest, sha256
    from src.behavior_pattern_mining.llm.formal_generation import prepare_call
    from src.behavior_pattern_mining.llm.pattern_extractor import (
        build_user_message,
        mode_label_from_path,
    )
    from src.behavior_pattern_mining.llm.prompt_states import table_state_ids
    from src.behavior_pattern_mining.llm.provenance import confirmed_failure, request_payload

    release = active_release()
    if not release or not model_id:
        raise ValueError("formal failure verification requires release and model")
    contract = read_json(directory / "generation_contract.json")
    payload = contract["payload"]
    if (
        contract.get("sha256") != digest(payload)
        or payload.get("formal_release_sha256") != release["sha256"]
    ):
        raise ValueError("formal generation contract mismatch")
    runtime = payload["runtime"]
    config = SimpleNamespace(
        **{
            k: runtime[k]
            for k in ("provider", "model_name", "temperature", "region_name", "max_tokens")
        }
    )
    active_release(config)
    context = payload["context"]
    condition = {"K": plan["n_states"], "h": plan["hamming_threshold"], "days": plan["train_days"]}
    if config.model_name != model_id or any(context.get(k) != v for k, v in condition.items()):
        raise ValueError("formal model or condition mismatch")
    state_table = run / "analysis/networks/states.txt"
    if (
        Path(context["state_table"]).resolve() != state_table.resolve()
        or sha256(state_table) != context["state_table_sha256"]
    ):
        raise ValueError("formal state table mismatch")
    preparation = run / "prepared.json"
    if (
        Path(context["input_preparation"]).resolve() != preparation.resolve()
        or sha256(preparation) != context["input_preparation_sha256"]
    ):
        raise ValueError("formal Hestia preparation mismatch")
    table = state_table.read_text(encoding="utf-8")
    if context["allowed_state_ids"] != table_state_ids(table) + (
        ["その他"] if "その他\t" in table else []
    ):
        raise ValueError("formal allowed state IDs mismatch")
    status = read_json(directory / f"generation_run_status_{run_id}.json")
    if (status.get("model"), status.get("method"), status.get("condition"), status.get("run")) != (
        model_id,
        "proposed",
        condition,
        run_id,
    ) or status.get("processing_complete") is not True:
        raise ValueError("formal run status mismatch")
    requests = directory / "requests"
    if list(requests.glob("*.pending")):
        raise RuntimeError("unresolved pending request")
    bands = release["payload"]["protocol"]["time_bands"]
    rows = status["time_bands"]
    if len(rows) != len(bands) or {row["time_band"] for row in rows} != set(bands):
        raise ValueError("missing or duplicate time bands")
    failed = False
    for cell in rows:
        band = cell["time_band"]
        group = f"run{run_id}_state_transition_{band}_attempt1"
        mode = run / "analysis/networks" / f"state_transition_{band}.json"
        prompt = build_user_message(
            (run / "analysis/prompt.md").read_text(encoding="utf-8"),
            mode.read_text(encoding="utf-8"),
            mode_label_from_path(mode),
        )
        if payload["requests"][mode.name] != prompt:
            raise ValueError("formal prompt differs from prepared inputs")
        expected = digest(request_payload(config, prompt))
        for request in requests.glob(f"run{run_id}_state_transition_{band}_attempt*.json"):
            if request.name.endswith("_response.json"):
                continue
            saved = read_json(request)
            if saved.get("sha256") != expected or digest(saved.get("payload")) != expected:
                raise ValueError("formal request mismatch")
        if cell["status"] == "success":
            if (
                prepare_call(directory, group, release, expected, context["allowed_state_ids"])
                is None
            ):
                raise ValueError("successful response is missing")
        elif cell["status"] == "failed":
            failure = confirmed_failure(directory, group, release, read_only=True)
            if any(
                cell.get(k) != failure.get(k)
                for k in ("status", "failure_class", "reason", "attempt")
            ):
                raise ValueError("formal failure record mismatch")
            failed = True
        else:
            raise ValueError("invalid time band status")
    if status.get("generation_complete") is failed:
        raise ValueError("formal completion status mismatch")
    return failed


def _verify_precreated_contract(directory: Path, run: Path, model_id: str) -> None:
    """Allow a contract-only directory only when it belongs to this prepared run."""
    from src.behavior_pattern_mining.generation_release import active_release, digest, sha256

    release = active_release()
    contract = read_json(directory / "generation_contract.json")
    payload = contract["payload"]
    context = payload["context"]
    plan = read_json(run / "run.json")["plan"]
    preparation = run / "prepared.json"
    if (
        not release
        or contract.get("sha256") != digest(payload)
        or payload.get("formal_release_sha256") != release["sha256"]
        or payload["runtime"].get("model_name") != model_id
        or model_id not in release["payload"]["protocol"]["models"]
        or Path(context["input_preparation"]).resolve() != preparation.resolve()
        or context["input_preparation_sha256"] != sha256(preparation)
        or (context.get("K"), context.get("h"), context.get("days"))
        != (plan["n_states"], plan["hamming_threshold"], plan["train_days"])
    ):
        raise ValueError("pre-created Hestia contract does not match this prepared run")


def _validate_llm_output(path: Path) -> None:
    """Reject syntactically valid JSON that cannot be scored by evaluation."""
    try:
        parse_predictions(read_json(path), require_labels=True)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid completed LLM output: {path} ({exc})") from exc


def _invalid_output_modes(payload: Any) -> set[str]:
    """Return modes that contributed an invalid record, or all modes if unclear."""
    all_modes = {"Midnight", "Morning", "Daytime", "Night"}
    if not isinstance(payload, list):
        return all_modes
    invalid_modes: set[str] = set()
    for record in payload:
        if not isinstance(record, dict):
            return all_modes
        sequence = record.get("sequence", record.get("遷移のパターン"))
        if (
            not isinstance(sequence, list)
            or not all(isinstance(item, str) for item in sequence)
            or not 2 <= len(sequence) <= 4
        ):
            interpretations = record.get("time_band_interpretations")
            if isinstance(interpretations, dict):
                invalid_modes.update(mode for mode in interpretations if mode in all_modes)
            else:
                mode = record.get("mode")
                if mode in all_modes:
                    invalid_modes.add(mode)
                else:
                    return all_modes
    return invalid_modes or all_modes


def _archive_invalid_llm_output(
    artifact_run: Path,
    index: int,
    output: Path,
) -> Path:
    """Preserve an unscorable response and clear only its affected mode checkpoints."""
    if formal_release_sha():
        raise ValueError(
            "invalid formal LLM output: preserve all response and checkpoint files; "
            "automatic archival and regeneration are forbidden"
        )
    payload = read_json(output) if output.is_file() else None
    modes = _invalid_output_modes(payload)
    prediction_dir = artifact_run / "predictions/llm"
    attempts_root = prediction_dir / "invalid_completed"
    attempt = 1
    while (attempts_root / f"run_{index}_attempt_{attempt}").exists():
        attempt += 1
    archive = attempts_root / f"run_{index}_attempt_{attempt}"
    archive.mkdir(parents=True)

    paths = [output, prediction_dir / f"complete_{index}.json"]
    # The output/metric filename parameters live in the experiment plan, so move
    # the run-specific metrics file by glob instead of re-deriving its name here.
    paths.extend(prediction_dir.glob(f"llm_modes_metrics_*_run{index}.csv"))
    for mode in modes:
        paths.extend(
            [
                prediction_dir / f"llm_mode_records_run{index}" / f"state_transition_{mode}.json",
                prediction_dir
                / f"llm_mode_records_run{index}"
                / f"state_transition_{mode}_raw.txt",
                prediction_dir
                / f"llm_mode_records_run{index}"
                / f"state_transition_{mode}_metrics.json",
            ]
        )
    for path in paths:
        if path.is_file():
            destination = archive / path.relative_to(prediction_dir)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(destination))
    return archive


def research_provenance(root: Path) -> dict[str, Any]:
    python = root / ".venv/bin/python"
    if not python.is_file():
        raise ValueError(f"research runtime missing: {python}")
    paths = [
        root / "experiment_config.py",
        root / "uv.lock",
        root / "pyproject.toml",
        root / "prompts/pattern_extraction_prompt.md",
        root / "scripts/run_build_network_from_labeled_casas.py",
    ]
    paths.extend((root / "src").rglob("*.py"))
    paths.extend((root / "configs").glob("*.yaml"))
    version = subprocess.run([str(python), "--version"], check=True, capture_output=True, text=True)
    return {
        "python": version.stdout.strip(),
        "files": {
            path.relative_to(root).as_posix(): file_hash(path)
            for path in sorted(set(paths))
            if path.is_file()
        },
        "adapter_sha256": file_hash(Path(__file__).with_name("research_worker.py")),
    }


def _worker(
    action: str,
    run: Path,
    root: Path,
    run_id: int = 1,
    llm_output_dir: Path | None = None,
    expected_model_id: str | None = None,
    stop_file: Path | None = None,
) -> None:
    environment = dict(os.environ)
    if expected_model_id:
        environment["BEDROCK_MODEL_ID"] = expected_model_id
    if stop_file is not None:
        environment["BPM_HESTIA_STOP_FILE"] = str(stop_file)
    if environment.get("BPM_GENERATION_RELEASE"):
        expected_worker = root / "Hestia/src/smart_home_sim/experiments/research_worker.py"
        if Path(__file__).with_name("research_worker.py").resolve() != expected_worker.resolve():
            raise ValueError("formal Hestia worker is outside the frozen research tree")
        environment["PYTHONPATH"] = os.pathsep.join((str(root), str(root / "Hestia/src")))
    runtime_root = (
        llm_output_dir.parent.parent / "runtime"
        if action == "extract" and llm_output_dir is not None
        else run / "runtime"
    )
    environment["MPLBACKEND"] = "Agg"
    environment["MPLCONFIGDIR"] = str(runtime_root / "matplotlib")
    log = runtime_root / f"{action}_{run_id}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(root / ".venv/bin/python"),
        str(Path(__file__).with_name("research_worker.py")),
        action,
        "--research-root",
        str(root),
        "--run",
        str(run),
        "--run-id",
        str(run_id),
    ]
    if llm_output_dir is not None:
        command.extend(["--llm-output-dir", str(llm_output_dir)])
    if expected_model_id is not None:
        command.extend(["--expected-model-id", expected_model_id])
    with log.open("w", encoding="utf-8") as stream:
        result = subprocess.run(
            command, cwd=run, env=environment, stdout=stream, stderr=subprocess.STDOUT, check=False
        )
    if (
        result.returncode == 75
        and action == "extract"
        and environment.get("BPM_GENERATION_RELEASE")
    ):
        raise _WorkerReportedIncomplete(f"inspect {log}")
    if result.returncode == 76 and stop_file is not None and stop_file.exists():
        raise InterruptedError("Hestia worker stopped before the next send")
    if result.returncode:
        raise RuntimeError(f"research {action} failed ({result.returncode}); inspect {log}")


def prepare(run: Path, research_root: Path) -> None:
    root = research_root.resolve()
    run = run.resolve()
    generated = read_json(run / "generated.json")
    verify_files(run, generated["files"])
    formal_sha = formal_release_sha()
    if formal_sha and generated.get("formal_release_sha256") != formal_sha:
        raise ValueError("Hestia generated inputs belong to a different release")
    if formal_sha and "h1_source" in generated:
        from src.behavior_pattern_mining.generation_release import active_release

        from smart_home_sim.experiments.h1_source import verify_h1_window

        verify_h1_window(run, active_release())
    source = research_provenance(root)
    marker = run / "prepared.json"
    if marker.exists():
        previous = read_json(marker)
        if formal_sha and previous.get("formal_release_sha256") != formal_sha:
            raise ValueError("Hestia prepared inputs belong to a different release")
        if previous["research"] != source:
            raise ValueError("research code/settings changed; use a new experiment output")
        verify_files(run, previous["files"])
        return
    analysis = run / "analysis"
    if analysis.exists() and any(analysis.iterdir()):
        raise ValueError(f"incomplete preparation at {analysis}; use a new output directory")
    analysis.mkdir(parents=True, exist_ok=True)
    _worker("prepare", run, root)
    write_json(
        marker,
        {
            "research": source,
            "files": {f"analysis/{name}": digest for name, digest in tree_hashes(analysis).items()},
            **({"formal_release_sha256": formal_sha} if formal_sha else {}),
        },
    )


def extraction_budget(run: Path, artifact_run: Path | None = None) -> dict[str, Any]:
    verify_prepared(run)
    modes = len(
        [
            path
            for path in (run / "analysis/networks").glob("state_transition_*.json")
            if path.name != "state_transition_all.json"
        ]
    )
    repetitions = read_json(run / "run.json")["plan"]["llm_runs"]
    settings = read_json(run / "analysis/llm_settings.json")
    artifact_run = artifact_run or run
    pending = [
        index
        for index in range(1, repetitions + 1)
        if not (artifact_run / f"predictions/llm/complete_{index}.json").exists()
    ]
    return {
        "run": str(run),
        "modes": modes,
        "repetitions": repetitions,
        "pending_run_ids": pending,
        "fresh_mode_calls_upper_bound": modes * len(pending),
        "parse_attempts_upper_bound": modes * len(pending) * settings["max_parse_retries"],
        **settings,
    }


def verify_prepared(run: Path) -> None:
    generated = read_json(run / "generated.json")
    prepared = read_json(run / "prepared.json")
    formal_sha = formal_release_sha()
    if formal_sha and (
        generated.get("formal_release_sha256") != formal_sha
        or prepared.get("formal_release_sha256") != formal_sha
    ):
        raise ValueError("Hestia prepared inputs belong to a different release")
    if formal_sha and "h1_source" in generated:
        from src.behavior_pattern_mining.generation_release import active_release

        from smart_home_sim.experiments.h1_source import verify_h1_window

        verify_h1_window(run, active_release())
    verify_files(run, generated["files"])
    expected = prepared["files"]
    verify_files(run, expected)
    actual = {f"analysis/{name}": digest for name, digest in tree_hashes(run / "analysis").items()}
    if actual != expected:
        raise ValueError(
            "analysis artifacts changed (including unexpected files); use a new output"
        )


def llm_output(run: Path, index: int, artifact_run: Path | None = None) -> Path:
    plan = read_json(run / "run.json")["plan"]
    return (
        (artifact_run or run)
        / "predictions/llm"
        / (
            f"llm_sequences_modes_{plan['n_states']}_{plan['hamming_threshold']}_"
            f"{plan['train_days']}days_{index}.json"
        )
    )


def extract(
    run: Path,
    research_root: Path,
    artifact_run: Path | None = None,
    model_id: str | None = None,
    stop_file: Path | None = None,
) -> None:
    verify_prepared(run)
    root = research_root.resolve()
    if read_json(run / "prepared.json")["research"] != research_provenance(root):
        raise ValueError("research code/settings changed after preparation")
    artifact_run = artifact_run or run
    request = artifact_run / "predictions/llm/request.json"
    model_metadata_path = artifact_run / "predictions/llm/model_metadata.json"
    if model_metadata_path.is_file() and model_id:
        recorded_model = read_json(model_metadata_path).get("model_id")
        if recorded_model != model_id:
            raise ValueError(
                f"LLM artifacts belong to a different model: {recorded_model!r} != {model_id!r}"
            )
    fingerprint = {
        "prepared_sha256": file_hash(run / "prepared.json"),
        "model_id": model_id,
    }
    if request.exists():
        previous_request = read_json(request)
        legacy_gemini_request = {
            "prepared_sha256": fingerprint["prepared_sha256"],
        }
        if previous_request != fingerprint and not (
            previous_request == legacy_gemini_request
            and model_id == "gemini-2.5-pro"
            and model_metadata_path.is_file()
        ):
            raise ValueError("LLM checkpoints belong to different inputs/settings")
    elif request.parent.exists() and any(request.parent.iterdir()):
        if formal_release_sha() and {p.name for p in request.parent.iterdir()} == {
            "generation_contract.json"
        }:
            _verify_precreated_contract(request.parent, run, model_id)
            write_json(request, fingerprint)
        else:
            raise ValueError("unbound LLM artifacts found; preserve them and use a new output")
    else:
        write_json(request, fingerprint)
    settings = read_json(run / "run.json")["plan"]
    incomplete = False
    for index in range(1, settings["llm_runs"] + 1):
        if stop_file is not None and stop_file.exists():
            raise InterruptedError("Hestia generation stopped before next run")
        marker = artifact_run / f"predictions/llm/complete_{index}.json"
        output = llm_output(run, index, artifact_run)
        if marker.exists():
            marker_record = read_json(marker)
            recorded_files = marker_record["files"]
            missing = [name for name in recorded_files if not (artifact_run / name).is_file()]
            if missing and formal_release_sha():
                checkpoints = artifact_run / f"predictions/llm/llm_mode_records_run{index}"
                recoverable = {
                    str(
                        (checkpoints / f"state_transition_{band}_{suffix}").relative_to(
                            artifact_run
                        )
                    )
                    for band in ("Morning", "Daytime", "Night", "Midnight")
                    for suffix in ("raw.txt", "metrics.json")
                }
                recoverable.add(str(output.relative_to(artifact_run)))
                if not set(missing).issubset(recoverable):
                    raise ValueError("formal completion has missing non-recoverable files")
                verify_files(
                    artifact_run, {k: v for k, v in recorded_files.items() if k not in missing}
                )
                if _verify_formal_run(
                    artifact_run / "predictions/llm", run, index, settings, model_id
                ):
                    raise ValueError("formal completion marker conflicts with a failed request")
                import hashlib

                backups = marker_record.get("recoverable_metrics", {})
                for name in missing:
                    if not name.endswith("_metrics.json"):
                        continue
                    text = backups.get(name)
                    if (
                        not isinstance(text, str)
                        or hashlib.sha256(text.encode("utf-8")).hexdigest() != recorded_files[name]
                    ):
                        raise ValueError(
                            "original metrics cannot be reconstructed from saved response"
                        )
                for name in missing:
                    if not name.endswith("_metrics.json"):
                        continue
                    target = artifact_run / name
                    with tempfile.NamedTemporaryFile(
                        mode="w", encoding="utf-8", dir=target.parent, delete=False
                    ) as stream:
                        stream.write(backups[name])
                        stream.flush()
                        os.fsync(stream.fileno())
                        temporary = Path(stream.name)
                    try:
                        os.link(temporary, target)
                    finally:
                        temporary.unlink()
                try:
                    _worker("extract", run, root, index, artifact_run / "predictions/llm", model_id,
                            **({"stop_file": stop_file} if stop_file is not None else {}))
                except _WorkerReportedIncomplete:
                    if _verify_formal_run(
                        artifact_run / "predictions/llm", run, index, settings, model_id
                    ):
                        raise ValueError(
                            "formal completion marker conflicts with a failed request"
                        ) from None
            verify_files(artifact_run, recorded_files)
            if formal_release_sha() and _verify_formal_run(
                artifact_run / "predictions/llm", run, index, settings, model_id
            ):
                raise ValueError("formal completion marker conflicts with a failed request")
            try:
                _validate_llm_output(output)
            except ValueError:
                archive = _archive_invalid_llm_output(artifact_run, index, output)
                print(f"Archived invalid LLM output for run {index}: {archive}")
            else:
                continue
        try:
            _worker(
                "extract",
                run,
                root,
                index,
                artifact_run / "predictions/llm",
                model_id,
                **({"stop_file": stop_file} if stop_file is not None else {}),
            )
        except _WorkerReportedIncomplete:
            if _verify_formal_run(artifact_run / "predictions/llm", run, index, settings, model_id):
                incomplete = True
                continue
        if not output.is_file():
            raise ValueError(f"missing or invalid completed LLM output: {output}")
        try:
            _validate_llm_output(output)
        except ValueError:
            _archive_invalid_llm_output(artifact_run, index, output)
            raise
        files = {output.relative_to(artifact_run).as_posix(): file_hash(output)}
        checkpoints = artifact_run / f"predictions/llm/llm_mode_records_run{index}"
        files.update(
            {
                path.relative_to(artifact_run).as_posix(): file_hash(path)
                for path in sorted(checkpoints.rglob("*"))
                if path.is_file()
            }
        )
        marker_record = {"files": files}
        if formal_release_sha():
            marker_record["recoverable_metrics"] = {
                name: (artifact_run / name).read_text(encoding="utf-8")
                for name in files
                if name.endswith("_metrics.json")
            }
        write_json(marker, marker_record)
    if incomplete:
        raise FormalGenerationIncomplete(
            "one or more formal requests failed; saved responses retained"
        )
