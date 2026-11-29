"""Formal-only response and completion checks; legacy generation is unchanged."""
from __future__ import annotations

import json
import re
from pathlib import Path

from src.behavior_pattern_mining.generation_release import digest, read_json, validate_run_grid


class InvalidGenerationResponse(ValueError):
    """A received invalid prediction is terminal, never a transport retry."""


class IncompleteGenerationResponse(InvalidGenerationResponse):
    """A provider reports that generation stopped at its output limit."""


def mechanical_format(text):
    """Remove only surrounding whitespace and a single whole-response code fence."""
    if not isinstance(text, str):
        raise InvalidGenerationResponse("response text is not a string")
    processed = text.strip()
    operations = ["trim_outer_whitespace"] if processed != text else []
    fence = re.fullmatch(r"```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```", processed, re.IGNORECASE)
    if fence:
        inner = fence.group(1)
        processed = inner.strip()
        operations.append("remove_outer_markdown_fence")
        if processed != inner:
            operations.append("trim_inner_outer_whitespace")
    return processed, operations


def process_formal_response(text, expected_band=None, stop_reason=None, allowed_state_ids=None, require_stop_reason=False):
    processed, operations = mechanical_format(text)
    if require_stop_reason and stop_reason is None:
        raise InvalidGenerationResponse("provider stop reason is missing")
    if stop_reason is not None and stop_reason not in {"end_turn", "max_tokens"}:
        raise InvalidGenerationResponse(f"provider stop reason is not a confirmed normal completion: {stop_reason}")
    validate_response(processed, expected_band, stop_reason, allowed_state_ids)
    return processed, operations


def validate_response(text, expected_band=None, stop_reason=None, allowed_state_ids=None):
    from src.behavior_pattern_mining.llm.client import parse_pattern_records_with_audit
    if stop_reason == "max_tokens":
        raise IncompleteGenerationResponse("output token limit reached; raw response retained, generation is incomplete")
    try:
        def unique_pairs(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError(f"duplicate JSON key: {key}")
                result[key] = value
            return result
        raw = json.loads(text, object_pairs_hook=unique_pairs)
        if not isinstance(raw, list):
            raise ValueError("expected a JSON array")
        records, audit = parse_pattern_records_with_audit(text)
        if audit["rejected_record_count"] or len(records) != len(raw):
            raise ValueError("partial/discarded response elements")
        full_keys = {"パターン名", "ADL系列ラベル", "解釈の根拠", "遷移のパターン"}
        strict_keys = {"time_band", "pattern_name", "adl_sequence", "rationale", "state_sequence"}
        for item in raw:
            if set(item) not in (full_keys, strict_keys):
                raise ValueError("unexpected output schema")
            if set(item) == strict_keys and expected_band is not None and item["time_band"] != expected_band:
                raise ValueError("Strict response time band differs from the request")
            if set(item) == strict_keys:
                from src.behavior_pattern_mining.evaluation.strict_ablation import normalize_strict_record
                if normalize_strict_record(item, item["time_band"]) is None:
                    raise ValueError("invalid Strict prediction")
            sequence = item.get("state_sequence", item.get("遷移のパターン"))
            labels = item.get("adl_sequence", item.get("ADL系列ラベル"))
            if (not isinstance(sequence, list) or not 2 <= len(sequence) <= 4
                    or not all(isinstance(x, str) and x.strip() for x in sequence)
                    or not isinstance(labels, list) or not labels
                    or not all(isinstance(x, str) and x.strip() for x in labels)):
                raise ValueError("invalid sequence or label array")
            if allowed_state_ids is not None:
                unknown = sorted(set(sequence) - set(allowed_state_ids))
                if unknown:
                    raise ValueError(f"state IDs absent from generation contract: {unknown}")
        return records
    except (ValueError, RuntimeError, TypeError, KeyError) as exc:
        raise InvalidGenerationResponse(f"invalid formal prediction; raw response retained: {exc}") from exc


def prepare_call(directory, name, release, expected_request_sha256, allowed_state_ids=None):
    """Recover success and enforce the cumulative per-request attempt budget."""
    directory = Path(directory)
    group = name.rsplit("_attempt", 1)[0]
    responses = sorted((directory / "requests").glob(f"{group}_attempt*_response.json"))
    import re
    indices = []
    completed = None
    for path in responses:
        match = re.fullmatch(re.escape(group) + r"_attempt([1-9][0-9]*)_response\.json", path.name)
        if not match:
            raise ValueError("unrecognized formal attempt record")
        indices.append(int(match.group(1)))
        request = read_json(path.with_name(path.name.split("_response", 1)[0] + ".json"))
        if request.get("sha256") != digest(request["payload"]) or request["sha256"] != expected_request_sha256:
            raise ValueError("formal retry/replay request differs from the frozen original request")
        row = read_json(path)
        if row.get("formal_release_sha256") != release.get("sha256") or row.get("attempt") != indices[-1]:
            raise ValueError("formal attempt release or sequence mismatch")
        status = row.get("status")
        if status == "response_received":
            processed, operations = process_formal_response(row["raw_response"], group.rsplit("_", 1)[-1],
                              (row.get("usage") or {}).get("stop_reason"), allowed_state_ids,
                              require_stop_reason=row.get("backend") == "aws-bedrock-converse")
            if "processed_response" in row and (row["processed_response"] != processed or
                    row.get("format_processing", {}).get("operations") != operations or
                    row.get("format_processing", {}).get("status") != "accepted"):
                raise ValueError("saved response processing record does not match raw response")
            row = {**row, "processed_response": processed}
            if completed is not None:
                raise ValueError("multiple successful responses for one formal request")
            completed = row
            continue
        if status not in {"service_error", "pre_send_failure"}:
            raise RuntimeError("formal attempt has unknown delivery status; manual investigation required")
        if not row.get("retryable", False):
            raise RuntimeError("formal attempt stopped after a non-retryable error; manual investigation required")
    if sorted(indices) != list(range(1, len(indices) + 1)):
        raise ValueError("formal attempt records are not consecutive")
    if completed is not None:
        return completed
    limit = release["payload"]["protocol"]["completion"]["application_attempt_limit"]
    if len(responses) >= limit:
        raise RuntimeError("formal transport attempt budget exhausted; no extra request sent")
    return None


def _array(path):
    value = read_json(path)
    if not isinstance(value, list):
        raise ValueError(f"expected output array: {path}")
    return value


def _contract(directory, release):
    contract = read_json(Path(directory) / "generation_contract.json")
    if contract.get("sha256") != digest(contract["payload"]):
        raise ValueError("invalid generation contract checksum")
    if contract["payload"].get("formal_release_sha256") != release["sha256"]:
        raise ValueError("generation artifacts do not belong to this frozen release")
    return contract["payload"]["runtime"]["model_name"]


def completion_rows(directory, kind, runs, bands, release):
    directory = Path(directory)
    model = _contract(directory, release)
    rows = []
    for run in runs:
        if kind == "proposed":
            for band in bands:
                stem = directory / f"llm_mode_records_run{run}" / f"state_transition_{band}"
                metric = read_json(stem.with_name(stem.name + "_metrics.json"))
                records = _array(stem.with_suffix(".json"))
                if metric.get("model") != model or metric.get("run") != run:
                    raise ValueError("proposed completion identity mismatch")
                rows.append({"run": run, "time_band": band, "status": metric.get("status")})
            outputs = list(directory.glob(f"llm_sequences_modes_*_{run}.json"))
            if len(outputs) != 1:
                raise ValueError("expected exactly one proposed merged run output")
            _array(outputs[0])
        elif kind == "direct":
            meta = read_json(directory / f"llm_direct_run{run}_metadata.json")
            if meta.get("model_id") != model or meta.get("run") != run or meta.get("llm_only_time_mode") != "split":
                raise ValueError("direct completion identity/time mode mismatch")
            _array(directory / f"{run}.json")
            rows.extend({"run": run, "time_band": item["time_period"], "status": item["status"]}
                        for item in meta["time_periods"])
        elif kind == "strict":
            meta = read_json(directory / f"run_{run}_metadata.json")
            if meta.get("status") != "complete" or meta.get("run_id") != run:
                raise ValueError("incomplete strict run")
            _array(directory / f"run_{run}.json")
            for item in meta["time_bands"]:
                if item.get("invalid_prediction"):
                    raise ValueError("invalid strict prediction blocks formal comparison")
                path = Path(item["normalized_output_path"])
                if not path.resolve().is_relative_to(directory.resolve()):
                    raise ValueError("strict normalized output is outside method directory")
                _array(path)
                rows.append({"run": run, "time_band": item["time_band"], "status": item["status"]})
        else:
            raise ValueError(f"unknown completion kind: {kind}")
    validate_run_grid({kind: rows}, runs, bands)
    return rows


def require_formal_completion(release, directories, requested_runs, expected_model=None):
    protocol = release["payload"]["protocol"]
    runs = protocol["run_ids"]
    if list(requested_runs) != runs:
        raise ValueError("formal comparison requires exactly the preregistered run IDs")
    models = {_contract(directory, release) for directory, _ in directories.values()}
    if len(models) != 1 or (expected_model is not None and models != {expected_model}):
        raise ValueError("formal methods must use the same preregistered model")
    for method, (directory, kind) in directories.items():
        if kind == "strict":
            expected = {"proposed": "proposed", "direct": "llm_only"}.get(method)
            contract = read_json(Path(directory) / "generation_contract.json")
            if expected is None or contract["payload"].get("context", {}).get("method") != expected:
                raise ValueError("formal Strict generation method mismatch")
            for run in runs:
                if read_json(Path(directory) / f"run_{run}_metadata.json").get("method") != expected:
                    raise ValueError("formal Strict run method mismatch")
    rows = {method: completion_rows(directory, kind, runs, protocol["time_bands"], release)
            for method, (directory, kind) in directories.items()}
    return validate_run_grid(rows, runs, protocol["time_bands"])


def validate_evaluation_args(args, release, *, selection=False):
    protocol = release["payload"]["protocol"]
    expected = {"runs": len(protocol["run_ids"]), "label_mode": "nine", "match_mode": "exact",
                "split_mode": "holdout", "generation_days": 14,
                "days": 14, "sensor_representation": "individual",
                "validation_start_day": 15, "validation_end_day": 154,
                "test_start_day": 155, "test_end_day": 220,
                "min_overlap_ratio_for_true_label": 0.1}
    for key, value in expected.items():
        if hasattr(args, key) and getattr(args, key) != value:
            raise ValueError(f"formal evaluation option mismatch: {key}")
    if getattr(args, "skip_missing_runs", False) or getattr(args, "skip_missing_conditions", False):
        raise ValueError("formal evaluation cannot skip missing runs/conditions")
    if getattr(args, "output_dir", None) and protocol["protocol_id"] not in Path(args.output_dir).parts:
        raise ValueError("formal output must use the new protocol namespace")
    if selection:
        if getattr(args, "artifact_namespace", None) != protocol["protocol_id"]:
            raise ValueError("formal selection requires the new artifact namespace")
        if getattr(args, "selection_metric", None) != protocol["aruba"]["selection_metric"]:
            raise ValueError("formal selection metric differs from protocol")
        for key in ("n_states_list", "hamming_thresholds"):
            expected_values = protocol["aruba"]["n_states" if key == "n_states_list" else key]
            if list(getattr(args, key)) != expected_values:
                raise ValueError(f"formal selection requires the full fixed grid: {key}")
        if getattr(args, "conditions_file", None):
            raise ValueError("formal selection cannot use a preselected conditions file")


def validate_selection_manifest(path, release):
    from src.behavior_pattern_mining.generation_release import selection_release
    release = selection_release(release)
    manifest = read_json(path)
    protocol = release["payload"]["protocol"]
    expected = {"formal_release_sha256": release["sha256"],
                "artifact_namespace": protocol["protocol_id"],
                "scoring_label_mode": "nine", "evaluation_role": "validation",
                "match_mode": "exact", "min_overlap_ratio_for_true_label": 0.1,
                "selection_metric": protocol["aruba"]["selection_metric"],
                "generation_days": 14, "validation_start_day": 15, "validation_end_day": 154,
                "test_start_day": 155, "test_end_day": 220}
    for key, value in expected.items():
        if manifest.get(key) != value:
            raise ValueError(f"selection manifest is not from the new formal validation: {key}")
    if manifest.get("model", {}).get("model_id") != protocol["aruba"]["selection_model"]:
        raise ValueError("formal selected condition must come from the preregistered Sol validation")
    return manifest
