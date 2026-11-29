"""Validate SwitchBot preparation against a fresh train-side reconstruction."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile

from src.behavior_pattern_mining.evaluation.evaluation10_switchbot import prepare, verify_preparation
from src.behavior_pattern_mining.generation_release import sha256

NAME = "switchbot_input_verification.json"
FILES = ("state_table.tsv", "train_state_segments.json", "test_state_segments.json", "frequency_patterns.json",
         *(f"network/state_transition_{band}.json" for band in ("all", "Morning", "Daytime", "Night", "Midnight")))


def verify(input_dir, record_path, release):
    from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_completion
    from src.behavior_pattern_mining.llm.formal_generation import validate_selection_manifest

    input_dir, record_path = Path(input_dir).resolve(), Path(record_path).resolve()
    record = json.loads(record_path.read_text(encoding="utf-8"))
    if record.get("release") != release["sha256"] or record.get("input_dir") != str(input_dir):
        raise ValueError("SwitchBot preparation does not belong to the generation release")
    preparation = verify_preparation(input_dir)
    selection_path = Path(preparation["evaluation7_condition"]["manifest"])
    selection = validate_selection_manifest(selection_path, release)
    validate_completion(selection_path, release)
    params = preparation["parameters"]
    if (params["n_states"], params["hamming_threshold"], params["smoothing_window_sec"]) != (
        selection["n_states"], selection["hamming_threshold"], release["payload"]["protocol"]["aruba"]["smoothing_window_sec"]
    ):
        raise ValueError("SwitchBot preparation differs from the validated selection")
    required = {str(input_dir / name) for name in FILES} | {str(input_dir / "preparation.json")}
    if set(record.get("files", {})) != required:
        raise ValueError("SwitchBot verification record has missing or extra inputs")
    if any(sha256(name) != expected for name, expected in record["files"].items()):
        raise ValueError("SwitchBot verified input checksum mismatch")
    return preparation


def prepare_verification(input_dir, record_path, release):
    from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_completion
    from src.behavior_pattern_mining.llm.formal_generation import validate_selection_manifest

    input_dir, record_path = Path(input_dir).resolve(), Path(record_path).resolve()
    if release["payload"]["protocol"].get("release_scope") != "downstream_generation":
        raise ValueError("SwitchBot verification requires a downstream release")
    if release["payload"]["protocol"]["protocol_id"] not in record_path.parts:
        raise ValueError("SwitchBot verification must use the downstream namespace")
    if record_path.exists():
        return verify(input_dir, record_path, release)
    preparation = verify_preparation(input_dir)
    selection_path = Path(preparation["evaluation7_condition"]["manifest"])
    selection = validate_selection_manifest(selection_path, release)
    validate_completion(selection_path, release)
    params = preparation["parameters"]
    if (params["n_states"], params["hamming_threshold"], params["smoothing_window_sec"]) != (
        selection["n_states"], selection["hamming_threshold"], release["payload"]["protocol"]["aruba"]["smoothing_window_sec"]
    ):
        raise ValueError("SwitchBot preparation differs from the validated selection")
    paths = [input_dir / name for name in FILES] + [input_dir / "preparation.json"]
    initial = {str(path): sha256(path) for path in paths}
    split = preparation["split"]
    with tempfile.TemporaryDirectory() as tmp:
        comparison = Path(tmp) / "prepared"
        rebuilt = prepare(snapshot_dir=Path(preparation["snapshot"]["directory"]), output_dir=comparison,
                          split_at=None, train_ratio=split["split_ratio"], n_states=params["n_states"],
                          hamming_threshold=params["hamming_threshold"], smoothing_window_sec=params["smoothing_window_sec"],
                          sampling_seconds=params["sampling_seconds"], min_sequence_length=params["min_sequence_length"],
                          max_sequence_length=params["max_sequence_length"], min_train_occurrences=params["min_train_occurrences"],
                          top_k_per_mode=params["top_k_per_mode"],
                          evaluation7_manifest=Path(preparation["evaluation7_condition"]["manifest"]))
        if rebuilt["split"] != split or any(sha256(comparison / name) != initial[str(input_dir / name)] for name in FILES):
            raise ValueError("SwitchBot regenerated inputs do not match the saved preparation")
    if any(sha256(name) != expected for name, expected in initial.items()):
        raise ValueError("SwitchBot inputs changed during verification")
    record_path.parent.mkdir(parents=True, exist_ok=True)
    with record_path.open("x", encoding="utf-8") as stream:
        json.dump({"release": release["sha256"], "input_dir": str(input_dir), "files": initial},
                  stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return verify(input_dir, record_path, release)
