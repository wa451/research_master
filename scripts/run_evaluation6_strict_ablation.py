#!/usr/bin/env python3
"""Generate Evaluation 6 Strict Ablation LLM artifacts without touching full-pipeline outputs."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from experiment_config import (
    BEDROCK_ESTIMATED_OUTPUT_TOKENS,
    BEDROCK_MAX_TOKENS,
    BEDROCK_REGION,
    BEDROCK_MODEL_ID,
    DATASET_NAME,
    LLM_MODEL_NAME,
    LLM_PROVIDER,
    LLM_TEMPERATURE,
    LLM_MAX_RETRIES_PER_RUN,
    SMOOTHING_WINDOW_SEC,
    TIME_MODES,
    current_model_identity,
    current_model_output_root,
    current_model_results_root,
)
from src.behavior_pattern_mining.data.sensor_representation import sensor_map_path
from src.behavior_pattern_mining.evaluation.strict_ablation import (
    ABLATION_FACTOR,
    COMPARISON_TYPE,
    OUTPUT_SCHEMA_VERSION,
    build_strict_prompt,
    load_strict_condition,
    normalize_strict_record,
    postprocess_strict_records,
    selection_manifest_provenance,
    sha256_file,
    strict_ablation_paths,
    strict_prompt_path,
)
from src.behavior_pattern_mining.llm import direct_log_extractor
from src.behavior_pattern_mining.llm.client import (
    call_llm,
    load_dotenv,
    parse_pattern_records,
    resolve_llm_runtime_config,
)
from src.behavior_pattern_mining.llm.result_paths import ensure_model_artifact_directory
from src.behavior_pattern_mining.visualization import state_transition_visualizer as stv


REPRESENTATION_DESCRIPTIONS = {
    "proposed": "入力は状態遷移ネットワークです。nodesとedgesに記録された情報だけを読み取ってください。",
    "llm_only": "入力は時刻順の代表状態列です。各行に記録された状態列だけを読み取ってください。" + direct_log_extractor.COMPACT_SERIES_LEGEND,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--best-condition-manifest", required=True, type=Path)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--dry-run", action="store_true", help="Build and inspect inputs without any LLM API call or artifact write.")
    parser.add_argument("--input-modes-dir",type=Path,default=None,help="Audited corrected STNs; avoids overwriting the historical picture directory.")
    parser.add_argument("--inspect-time-band", choices=list(TIME_MODES), default="Morning")
    parser.add_argument("--n-states", type=int, default=None, help="Validation-only override; must match the manifest.")
    parser.add_argument("--hamming-threshold", type=int, default=None, help="Validation-only override; must match the manifest.")
    parser.add_argument("--formal-output-dir", type=Path, default=None,
                        help="Isolated downstream generation root; requires a downstream release.")
    parser.add_argument("--formal-stage", choices=("prepare", "verify", "run"), default=None)
    parser.add_argument("--confirm-release", default=None)
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
    return parser.parse_args()


def _validate_overrides(args: argparse.Namespace, condition: Any) -> None:
    if args.runs < 1:
        raise ValueError("--runs must be >= 1")
    if args.n_states is not None and args.n_states != condition.n_states:
        raise ValueError("--n-states conflicts with --best-condition-manifest")
    if args.hamming_threshold is not None and args.hamming_threshold != condition.hamming_threshold:
        raise ValueError("--hamming-threshold conflicts with --best-condition-manifest")


def _load_direct_series(condition: Any, state_table: Path, source_log: Path | None = None) -> dict[str, str]:
    """Build the same network-equivalent mapped series used by the current direct baseline."""
    source_log = source_log or direct_log_extractor.INPUT_LOG_PATH
    csv_path, tmpdir, _ = direct_log_extractor.prepare_input_csv(
        source_log,
        sensor_map_path(ROOT_DIR, condition.sensor_representation),
        f"{DATASET_NAME}_{condition.sensor_representation}",
    )
    try:
        visualizer = stv.StateTransitionVisualizer(
            n_representative_states=condition.n_states,
            hamming_threshold=condition.hamming_threshold,
            data_duration_days=condition.generation_days,
            smoothing_window_sec=SMOOTHING_WINDOW_SEC,
        )
        vectors = visualizer.create_state_vectors(visualizer.load_data(str(csv_path)))
        _, vector_to_label = direct_log_extractor.load_state_definition(state_table)
        labels, _ = direct_log_extractor.map_vectors_to_states(
            vectors, vector_to_label, condition.hamming_threshold,
            sensor_columns=direct_log_extractor.load_state_mapping(state_table)[0],
        )
        grouped = direct_log_extractor.segmented_time_period_lines(visualizer, labels)
        return {band: "\n".join(direct_log_extractor.compact_segmented_lines(items, band)) for band, items in grouped.items()}
    finally:
        if tmpdir is not None:
            tmpdir.cleanup()


def _stn_inputs(network_dir: Path) -> dict[str, str]:
    paths = {band: network_dir / f"state_transition_{band}.json" for band in TIME_MODES}
    missing = [str(path) for path in paths.values() if not path.exists()]
    if missing:
        raise FileNotFoundError("Strict ablation STN inputs are missing:\n- " + "\n- ".join(missing))
    return {band: path.read_text(encoding="utf-8") for band, path in paths.items()}


def _provenance(
    *,
    condition: Any,
    identity: Any,
    prompt_path: Path,
    state_table: Path,
    source_log: Path,
    manifest_path: Path,
) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    generation_start = manifest.get("generation_start")
    generation_end = manifest.get("generation_end")
    if not generation_start or not generation_end:
        raise ValueError("strict ablation manifest must record generation_start and generation_end")
    generation_start_dt = datetime.fromisoformat(str(generation_start))
    test_start = generation_start_dt + timedelta(days=condition.test_start_day - 1)
    test_end = generation_start_dt + timedelta(days=condition.test_end_day)
    return {
        "comparison_type": COMPARISON_TYPE,
        "ablation_factor": ABLATION_FACTOR,
        "output_schema_version": OUTPUT_SCHEMA_VERSION,
        "model": {"provider": identity.provider, "model_id": identity.model_id, "result_name": identity.result_name},
        "selection_manifest": selection_manifest_provenance(manifest_path),
        "n_states": condition.n_states,
        "hamming_threshold": condition.hamming_threshold,
        "sensor_representation": condition.sensor_representation,
        "source_log": str(source_log),
        "source_log_sha256": sha256_file(source_log),
        "state_table": str(state_table),
        "state_table_sha256": sha256_file(state_table),
        "prompt_path": str(prompt_path),
        "prompt_sha256": sha256_file(prompt_path),
        "preprocessing": {
            "sampling_interval": "1s",
            "smoothing_window_sec": SMOOTHING_WINDOW_SEC,
            "state_mapping": "exact_then_nearest_hamming_with_state_table_tiebreak",
            "time_bands": {band: list(bounds) for band, bounds in TIME_MODES.items()},
        },
        "generation_days": condition.generation_days,
        "generation_start": str(generation_start),
        "generation_end": str(generation_end),
        "validation_start_day": condition.validation_start_day,
        "validation_end_day": condition.validation_end_day,
        "test_start_day": condition.test_start_day,
        "test_end_day": condition.test_end_day,
        "test_start": test_start.isoformat(sep=" "),
        "test_end": test_end.isoformat(sep=" "),
    }


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _valid_completed_band(entry: dict[str, Any]) -> bool:
    """Reuse successful strict outputs, including a legitimate empty prediction."""
    normalized_path = entry.get("normalized_output_path")
    if entry.get("status") != "success" or not normalized_path:
        return False
    records = _read_json(Path(normalized_path), None)
    return isinstance(records, list) and all(
        isinstance(record, dict)
        and set(record) == {"time_band", "pattern_name", "adl_sequence", "rationale", "state_sequence"}
        and bool(record["adl_sequence"])
        and bool(record["rationale"])
        and 2 <= len(record["state_sequence"]) <= 4
        for record in records
    )


def _method_contract(method, inputs, prompt_template, state_table_text, provenance, llm_config):
    from src.behavior_pattern_mining.llm.provenance import generation_contract
    from src.behavior_pattern_mining.llm.prompt_states import table_state_ids
    prompts = {band: build_strict_prompt(
        prompt_template, state_table=state_table_text, time_band=band,
        representation_description=REPRESENTATION_DESCRIPTIONS[method], representation_data=data,
    ) for band, data in inputs.items()}
    return generation_contract(llm_config, prompts, {
        "provenance": provenance, "method": method, "max_attempts": LLM_MAX_RETRIES_PER_RUN,
        "allowed_state_ids": table_state_ids(state_table_text) + (["その他"] if "その他\t" in state_table_text else []),
    })


def _verify_formal_band(method_dir, run_id, band, prompt, config, release, contract, entry):
    from src.behavior_pattern_mining.generation_release import digest
    from src.behavior_pattern_mining.llm.client import parse_pattern_records_with_audit
    from src.behavior_pattern_mining.llm.formal_generation import prepare_call
    from src.behavior_pattern_mining.llm.provenance import request_payload
    group = f"run{run_id}_{band}"
    if (method_dir / "requests" / f"{group}.pending").exists():
        raise RuntimeError("formal Strict checkpoint has an unresolved pending request")
    saved = prepare_call(method_dir, f"{group}_attempt1", release, digest(request_payload(config, prompt)),
                         contract["payload"]["context"]["allowed_state_ids"])
    if saved is None:
        raise ValueError("formal Strict checkpoint lacks a saved response")
    parsed, audit = parse_pattern_records_with_audit(saved["processed_response"])
    canonical = [record for item in parsed if (record := normalize_strict_record(item, band)) is not None]
    if len(canonical) != len(parsed) or audit["rejected_record_count"]:
        raise ValueError("formal Strict checkpoint response is invalid")
    parsed_path = Path(entry["parsed_output_path"]).resolve()
    if not parsed_path.is_relative_to(method_dir.resolve()) or _read_json(parsed_path, None) != parsed:
        raise ValueError("formal Strict parsed checkpoint differs from saved response")
    normalized = Path(entry["normalized_output_path"]).resolve()
    if not normalized.is_relative_to(method_dir.resolve()):
        raise ValueError("formal Strict checkpoint is outside the method directory")
    if _read_json(normalized, None) != postprocess_strict_records(canonical):
        raise ValueError("formal Strict checkpoint differs from saved response")


def _generate_method(
    *,
    method: str,
    inputs: dict[str, str],
    prompt_template: str,
    state_table_text: str,
    method_dir: Path,
    provenance: dict[str, Any],
    llm_config: Any,
    run_id: int,
) -> None:
    from src.behavior_pattern_mining.llm.provenance import (
        ensure_generation_contract, generation_contract, recorded_call,
    )
    from src.behavior_pattern_mining.generation_release import active_release
    formal_release = active_release(llm_config)
    contract = _method_contract(method, inputs, prompt_template, state_table_text, provenance, llm_config)
    ensure_generation_contract(method_dir, contract, list(method_dir.glob("run_*.json")))
    metadata_path = method_dir / f"run_{run_id}_metadata.json"
    previous_metadata = _read_json(metadata_path, {})
    previous_bands = {
        str(entry.get("time_band")): entry
        for entry in previous_metadata.get("time_bands", [])
        if isinstance(entry, dict) and entry.get("time_band")
    }
    time_band_metadata: list[dict[str, Any]] = []
    for time_band, representation_data in inputs.items():
        previous_entry = previous_bands.get(time_band, {"time_band": time_band})
        if previous_entry.get("invalid_prediction"):
            if formal_release:
                from src.behavior_pattern_mining.llm.provenance import confirmed_failure
                confirmed_failure(method_dir, f"run{run_id}_{time_band}_attempt1", formal_release)
            time_band_metadata.append(previous_entry)
            continue
        if formal_release and previous_entry.get("status") == "success" and not _valid_completed_band(previous_entry):
            raise ValueError("formal Strict checkpoint is missing or malformed")
        if _valid_completed_band(previous_entry):
            if formal_release:
                prompt = build_strict_prompt(
                    prompt_template, state_table=state_table_text, time_band=time_band,
                    representation_description=REPRESENTATION_DESCRIPTIONS[method], representation_data=representation_data,
                )
                _verify_formal_band(method_dir, run_id, time_band, prompt, llm_config, formal_release, contract, previous_entry)
            time_band_metadata.append(previous_entry)
            continue

        prompt = build_strict_prompt(
            prompt_template,
            state_table=state_table_text,
            time_band=time_band,
            representation_description=REPRESENTATION_DESCRIPTIONS[method],
            representation_data=representation_data,
        )
        attempts = list(previous_entry.get("attempts", []))
        if len(attempts) >= LLM_MAX_RETRIES_PER_RUN:
            if formal_release:
                raise RuntimeError("unresolved Strict attempt history cannot be treated as complete")
            time_band_metadata.append(previous_entry)
            continue
        attempt_number = len(attempts) + 1
        entry: dict[str, Any] = {"time_band": time_band, "status": "failure", "attempts": attempts}
        raw_response_path: Path | None = None
        parsed_path: Path | None = None
        try:
            response_text, backend, usage, duration_sec = recorded_call(llm_config, prompt,
                method_dir, f"run{run_id}_{time_band}_attempt{attempt_number}", call_llm)
            raw_response_path = method_dir / "raw_api" / f"run_{run_id}_{time_band}_attempt_{attempt_number}.txt"
            raw_response_path.parent.mkdir(parents=True, exist_ok=True)
            from src.behavior_pattern_mining.generation_release import active_release
            from src.behavior_pattern_mining.llm.provenance import original_response
            original_text = (original_response(method_dir, f"run{run_id}_{time_band}_attempt{attempt_number}")
                             if active_release(llm_config) else response_text)
            if formal_release and raw_response_path.exists() and raw_response_path.read_text(encoding="utf-8") != original_text:
                raise ValueError("formal Strict raw checkpoint differs from saved response")
            if not formal_release or not raw_response_path.exists():
                raw_response_path.write_text(original_text, encoding="utf-8")
            from src.behavior_pattern_mining.llm.client import parse_pattern_records_with_audit
            parsed, parsing_audit = parse_pattern_records_with_audit(response_text)
            parsed_path = method_dir / "parsed" / f"run_{run_id}_{time_band}_attempt_{attempt_number}.json"
            if formal_release and parsed_path.exists() and _read_json(parsed_path, None) != parsed:
                raise ValueError("formal Strict parsed checkpoint differs from saved response")
            if not formal_release or not parsed_path.exists():
                _write_json(parsed_path, parsed)
            canonical = [
                record for item in parsed
                if (record := normalize_strict_record(item, time_band)) is not None
            ]
            entry.update(parsing_audit)
            if len(canonical) != len(parsed) or parsing_audit["rejected_record_count"]:
                entry["invalid_prediction"] = True
                raise RuntimeError("strict schema rejected records; raw response retained, no partial output accepted")
            normalized_path = method_dir / "normalized" / f"run_{run_id}_{time_band}.json"
            normalized = postprocess_strict_records(canonical)
            if formal_release and normalized_path.exists() and _read_json(normalized_path, None) != normalized:
                raise ValueError("formal Strict normalized checkpoint differs from saved response")
            if not formal_release or not normalized_path.exists():
                _write_json(normalized_path, normalized)
            attempt = {
                "attempt": attempt_number,
                "status": "success",
                "raw_response_path": str(raw_response_path),
                "parsed_output_path": str(parsed_path),
                "normalized_output_path": str(normalized_path),
                "backend": backend,
                "duration_sec": duration_sec,
                "prompt_tokens": usage.get("prompt_tokens"),
                "response_tokens": usage.get("response_tokens"),
                "total_tokens": usage.get("total_tokens"),
                "parsed_record_count": len(parsed),
                "normalized_record_count": len(canonical),
            }
            entry.update(attempt)
            entry.update({
                "status": "success",
                "attempts": [*attempts, attempt],
            })
        except Exception as exc:  # Preserve a failed run for paired-run selection.
            from src.behavior_pattern_mining.llm.formal_generation import InvalidGenerationResponse
            if formal_release and not isinstance(exc, InvalidGenerationResponse):
                # Unknown delivery, transport and integrity errors must stop before
                # another independent band can be sent in formal execution.
                raise
            if formal_release:
                from src.behavior_pattern_mining.llm.provenance import confirmed_failure
                entry.update(confirmed_failure(method_dir, f"run{run_id}_{time_band}_attempt1", formal_release))
            if isinstance(exc, InvalidGenerationResponse) or (raw_response_path is not None and parsed_path is None):
                entry["invalid_prediction"] = True
            failure = {
                "attempt": attempt_number,
                "status": "failure",
                "error": str(exc),
                "raw_response_path": str(raw_response_path) if raw_response_path else None,
                "parsed_output_path": str(parsed_path) if parsed_path else None,
            }
            entry.update({"error": str(exc), "attempts": [*attempts, failure]})
        time_band_metadata.append(entry)

    status = "complete" if all(row["status"] == "success" for row in time_band_metadata) else "failed"
    metadata = {
        **provenance,
        "method": method,
        "run_id": run_id,
        "status": status,
        "generated_at": previous_metadata.get("generated_at") or datetime.now(timezone.utc).isoformat(),
        "generation_contract_sha256": contract["sha256"],
        "time_bands": time_band_metadata,
    }
    if status == "complete":
        interpretations = [{"model_id": llm_config.model_name, "pipeline": "strict", "method": method, "run": run_id,
                            "time_band": entry["time_band"], "record": record}
                           for entry in time_band_metadata
                           for record in _read_json(Path(entry["parsed_output_path"]), [])]
        normalized_records = [
            record
            for entry in time_band_metadata
            for record in _read_json(Path(entry["normalized_output_path"]), [])
        ]
        merged = postprocess_strict_records(normalized_records)
        interpretation_path = method_dir / f"all_interpretations_run{run_id}.json"
        merged_path = method_dir / f"run_{run_id}.json"
        if formal_release:
            for path, value in ((interpretation_path, interpretations), (merged_path, merged)):
                if path.exists() and _read_json(path, None) != value:
                    raise ValueError("formal Strict run output differs from saved responses")
        _write_json(interpretation_path, interpretations)
        _write_json(merged_path, merged)
    _write_json(metadata_path, metadata)
    if formal_release:
        from src.behavior_pattern_mining.llm.provenance import write_generation_status
        observations = [{"time_band": item["time_band"],
                         **({k: item[k] for k in ("status", "failure_class", "reason", "attempt") if k in item}
                            if item.get("invalid_prediction") else {"status": "success"})}
                        for item in time_band_metadata]
        write_generation_status(method_dir, run_id, llm_config.model_name, method,
            {"K": provenance.get("n_states"), "h": provenance.get("hamming_threshold"), "days": provenance.get("generation_days")},
            observations, formal_release["payload"]["protocol"]["run_ids"], formal_release["payload"]["protocol"]["time_bands"])


def main() -> None:
    args = parse_args()
    from src.behavior_pattern_mining.generation_release import active_release
    formal_release = active_release()
    downstream = formal_release and formal_release["payload"]["protocol"].get("release_scope") == "downstream_generation"
    if downstream:
        if args.formal_output_dir is None or args.formal_stage is None:
            raise ValueError("downstream Strict generation requires an isolated output and stage")
        if formal_release["payload"]["protocol"]["protocol_id"] not in args.formal_output_dir.resolve().parts:
            raise ValueError("Strict output must use the downstream release namespace")
        if args.formal_stage == "run":
            import os
            if args.confirm_release != formal_release["sha256"] or os.environ.get("BPM_ALLOW_EXTERNAL_API") != "1":
                raise ValueError("Strict generation requires explicit release confirmation and API permission")
    elif getattr(args, "formal_output_dir", None) is not None or getattr(args, "formal_stage", None) is not None:
        raise ValueError("formal Strict options require a downstream release")
    if formal_release:
        from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import selected_14_preparation
        _, prepared = selected_14_preparation(args.best_condition_manifest, formal_release)
        if args.runs != len(formal_release["payload"]["protocol"]["run_ids"]):
            raise ValueError("formal Strict generation requires all five runs")
    condition = load_strict_condition(args.best_condition_manifest)
    _validate_overrides(args, condition)
    identity = current_model_identity()
    paths = strict_ablation_paths(
        project_root=ROOT_DIR, results_root=current_model_results_root(), output_root=current_model_output_root(),
        dataset=DATASET_NAME, condition=condition,
    )
    source_log = direct_log_extractor.INPUT_LOG_PATH
    if downstream:
        from dataclasses import replace
        target = args.formal_output_dir.resolve()
        paths = replace(paths, root=target, proposed_dir=target / "proposed", llm_only_dir=target / "llm_only",
                        state_table=Path(prepared["state_table"]), network_dir=Path(prepared["state_table"]).parent)
        source_log = Path(prepared["source"])
    if getattr(args,"input_modes_dir",None) is not None:
        from dataclasses import replace
        paths=replace(paths,network_dir=args.input_modes_dir)
    prompt_path = strict_prompt_path(ROOT_DIR)
    required = [prompt_path, paths.state_table, source_log]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError("Strict ablation inputs are missing:\n- " + "\n- ".join(missing))
    if formal_release:
        from src.behavior_pattern_mining.generation_release import sha256
        protocol = formal_release["payload"]["protocol"]
        if identity.model_id not in protocol["models"] or SMOOTHING_WINDOW_SEC != protocol["aruba"]["smoothing_window_sec"]:
            raise ValueError("formal Strict model or preprocessing mismatch")
        expected_network_dir = Path(prepared["state_table"]).parent
        if (sha256(paths.state_table) != sha256(prepared["state_table"])
                or sha256(source_log) != sha256(prepared["source"])
                or sha256(sensor_map_path(ROOT_DIR, condition.sensor_representation)) != sha256(prepared["sensor_map"])):
            raise ValueError("formal Strict source or state definition mismatch")
        for band in protocol["time_bands"]:
            name = f"state_transition_{band}.json"
            if sha256(paths.network_dir / name) != sha256(expected_network_dir / name):
                raise ValueError("formal Strict network differs from the selected input")
    stn_inputs = _stn_inputs(paths.network_dir)
    direct_inputs = _load_direct_series(condition, paths.state_table, source_log) if downstream else _load_direct_series(condition, paths.state_table)
    prompt_template = prompt_path.read_text(encoding="utf-8")
    state_table_text = paths.state_table.read_text(encoding="utf-8")
    provenance = _provenance(
        condition=condition, identity=identity, prompt_path=prompt_path,
        state_table=paths.state_table, source_log=source_log,
        manifest_path=args.best_condition_manifest,
    )

    if args.dry_run:
        band = args.inspect_time_band
        for method, inputs in (("proposed", stn_inputs), ("llm_only", direct_inputs)):
            message = build_strict_prompt(
                prompt_template, state_table=state_table_text, time_band=band,
                representation_description=REPRESENTATION_DESCRIPTIONS[method], representation_data=inputs[band],
            )
            print(f"{method}: time_band={band} input_characters={len(message)} approximate_tokens={len(message) // 4}")
        print("dry-run complete: no LLM API call and no artifact write")
        return

    load_dotenv(ROOT_DIR / ".env")
    llm_config = resolve_llm_runtime_config(
        default_provider=LLM_PROVIDER, gemini_model_name=LLM_MODEL_NAME, temperature=LLM_TEMPERATURE,
        bedrock_region=BEDROCK_REGION, bedrock_model_id=BEDROCK_MODEL_ID,
        bedrock_max_tokens=BEDROCK_MAX_TOKENS, bedrock_estimated_output_tokens=BEDROCK_ESTIMATED_OUTPUT_TOKENS,
    )
    if llm_config.model_name != identity.model_id:
        raise RuntimeError("active LLM runtime does not match the result namespace model")
    from src.behavior_pattern_mining.llm.provenance import ensure_generation_contract
    if downstream:
        from src.behavior_pattern_mining.generation_release import digest
        from src.behavior_pattern_mining.llm.provenance import request_payload
        for method, inputs, directory in (("proposed", stn_inputs, paths.proposed_dir),
                                          ("llm_only", direct_inputs, paths.llm_only_dir)):
            contract = _method_contract(method, inputs, prompt_template, state_table_text, provenance, llm_config)
            prompts = contract["payload"]["requests"]
            cells = [{"run": run, "time_band": band,
                      "request_sha256": digest(request_payload(llm_config, prompts[band]))}
                     for run in formal_release["payload"]["protocol"]["run_ids"]
                     for band in formal_release["payload"]["protocol"]["time_bands"]]
            plan = {"release": formal_release["sha256"], "contract": contract["sha256"],
                    "method": method, "cells": cells}
            plan_path = directory / "generation_plan.json"
            outputs = list(directory.glob("run_*.json")) + list((directory / "requests").glob("*"))
            if plan_path.exists():
                if _read_json(plan_path, None) != plan:
                    raise ValueError("formal Strict request plan differs")
            elif args.formal_stage != "prepare" or outputs:
                raise ValueError("formal Strict request plan is missing or has unverified outputs")
            ensure_generation_contract(directory, contract, outputs, read_only=args.formal_stage != "prepare")
            if not (directory / "generation_contract.json").is_file():
                raise ValueError("formal Strict generation contract is missing")
            if args.formal_stage == "prepare" and not plan_path.exists():
                ensure_model_artifact_directory(
                    directory, identity, temperature=llm_config.temperature, region=llm_config.region_name,
                    max_tokens=llm_config.max_tokens,
                    extra={"comparison_type": COMPARISON_TYPE, "output_schema_version": OUTPUT_SCHEMA_VERSION},
                )
                from src.behavior_pattern_mining.evaluation.evaluation7_formal import write_json
                write_json(plan_path, plan)
        if args.formal_stage in ("prepare", "verify"):
            print(json.dumps({"release": formal_release["sha256"], "requests": 40}, ensure_ascii=False))
            return
        if args.workers > 1:
            from src.behavior_pattern_mining.llm.parallel_generation import prefetch_requests
            parallel_methods = []
            for method, inputs, directory in (("proposed", stn_inputs, paths.proposed_dir),
                                              ("llm_only", direct_inputs, paths.llm_only_dir)):
                contract = _method_contract(method, inputs, prompt_template, state_table_text, provenance, llm_config)
                for run_id in formal_release["payload"]["protocol"]["run_ids"]:
                    metadata = _read_json(directory / f"run_{run_id}_metadata.json", {})
                    for entry in metadata.get("time_bands", []):
                        if _valid_completed_band(entry):
                            band = entry["time_band"]
                            _verify_formal_band(directory, run_id, band, contract["payload"]["requests"][band],
                                                llm_config, formal_release, contract, entry)
                        elif entry.get("status") == "success":
                            raise ValueError("formal Strict checkpoint is missing or malformed")
                    if metadata.get("status") == "complete":
                        entries = metadata.get("time_bands", [])
                        if (metadata.get("run_id") != run_id or metadata.get("method") != method
                                or len(entries) != len(inputs) or {row.get("time_band") for row in entries} != set(inputs)):
                            raise ValueError("formal Strict completed run has missing or duplicate time bands")
                        merged = postprocess_strict_records([record for entry in entries
                            for record in _read_json(Path(entry["normalized_output_path"]), [])])
                        output = directory / f"run_{run_id}.json"
                        if output.exists() and _read_json(output, None) != merged:
                            raise ValueError("formal Strict run output differs from saved responses")
                        interpretations = [{"model_id": llm_config.model_name, "pipeline": "strict", "method": method,
                                            "run": run_id, "time_band": entry["time_band"], "record": record}
                                           for entry in entries for record in _read_json(Path(entry["parsed_output_path"]), [])]
                        detail = directory / f"all_interpretations_run{run_id}.json"
                        if detail.exists() and _read_json(detail, None) != interpretations:
                            raise ValueError("formal Strict interpretations differ from saved responses")
                plan = _read_json(directory / "generation_plan.json", {})
                prefetch_requests(directory, contract, plan, formal_release, llm_config, call_llm,
                                  workers=args.workers, mode_names=False, preflight_only=True)
                parallel_methods.append((directory, contract, plan))
            for directory, contract, plan in parallel_methods:
                prefetch_requests(directory, contract, plan, formal_release, llm_config, call_llm,
                                  workers=args.workers, mode_names=False)
    for method, inputs, directory in (("proposed", stn_inputs, paths.proposed_dir), ("llm_only", direct_inputs, paths.llm_only_dir)):
        ensure_generation_contract(directory,
            _method_contract(method, inputs, prompt_template, state_table_text, provenance, llm_config),
            list(directory.glob("run_*.json")), read_only=True)
    for method_dir in (paths.proposed_dir, paths.llm_only_dir):
        ensure_model_artifact_directory(
            method_dir, identity, temperature=llm_config.temperature, region=llm_config.region_name,
            max_tokens=llm_config.max_tokens,
            extra={"comparison_type": COMPARISON_TYPE, "output_schema_version": OUTPUT_SCHEMA_VERSION},
        )
    _write_json(paths.root / "manifest.json", {
        **provenance, "best_condition_manifest": str(args.best_condition_manifest),
        "runs_requested": args.runs, "strict_generation_contract": "Day 1-14 only; Day 155-220 is evaluation-only",
    })
    for run_id in range(1, args.runs + 1):
        for method, inputs, directory in (("proposed", stn_inputs, paths.proposed_dir), ("llm_only", direct_inputs, paths.llm_only_dir)):
            _generate_method(method=method, inputs=inputs, prompt_template=prompt_template, state_table_text=state_table_text,
                             method_dir=directory, provenance=provenance, llm_config=llm_config, run_id=run_id)
    failed = [str(directory / f"run_{run_id}_metadata.json")
              for directory in (paths.proposed_dir, paths.llm_only_dir)
              for run_id in range(1, args.runs + 1)
              if _read_json(directory / f"run_{run_id}_metadata.json", {}).get("status") != "complete"]
    if failed:
        raise RuntimeError("Strict generation is incomplete; do not score as completed runs: " + ", ".join(failed))
    print(f"Strict ablation generation saved to: {paths.root}")


if __name__ == "__main__":
    main()
