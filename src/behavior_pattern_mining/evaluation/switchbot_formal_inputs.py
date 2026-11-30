"""Validate SwitchBot preparation against a fresh train-side reconstruction."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import tempfile

from src.behavior_pattern_mining.evaluation.evaluation10_switchbot import prepare, verify_preparation
from src.behavior_pattern_mining.generation_release import sha256

NAME = "switchbot_input_verification.json"
FILES = ("state_table.tsv", "train_state_segments.json", "test_state_segments.json", "frequency_patterns.json",
         *(f"network/state_transition_{band}.json" for band in ("all", "Morning", "Daytime", "Night", "Midnight")))
REUSE_DEPENDENCIES = frozenset({
    "src/behavior_pattern_mining/evaluation/switchbot_formal_inputs.py",
    "src/behavior_pattern_mining/evaluation/evaluation10_switchbot.py",
    "src/behavior_pattern_mining/evaluation/evaluation7_completion.py",
    "src/behavior_pattern_mining/llm/formal_generation.py",
    "src/behavior_pattern_mining/data/state_vectors.py",
    "src/behavior_pattern_mining/states/state_mapping.py",
    "src/behavior_pattern_mining/baselines/frequency.py",
})


def _verification_ast(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    tree.body = [node for node in tree.body if not (
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in {"reuse_verification", "_verification_ast"}
        or isinstance(node, ast.Import) and any(alias.name == "ast" for alias in node.names)
        or isinstance(node, (ast.Assign, ast.AnnAssign))
        and any(isinstance(target, ast.Name) and target.id == "REUSE_DEPENDENCIES"
                for target in (node.targets if isinstance(node, ast.Assign) else [node.target]))
    )]
    return ast.dump(tree, include_attributes=False)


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


def reuse_verification(input_dir, record_path, release, origin_release_path, origin_record_path):
    from src.behavior_pattern_mining.generation_release import check_release

    input_dir, record_path = Path(input_dir).resolve(), Path(record_path).resolve()
    origin_release_path, origin_record_path = Path(origin_release_path).resolve(), Path(origin_record_path).resolve()
    origin = check_release(origin_release_path, origin_release_path.parent / "source")
    protocol, old_protocol = release["payload"]["protocol"], origin["payload"]["protocol"]
    if (protocol.get("release_scope") != "downstream_generation"
            or old_protocol.get("release_scope") != "downstream_generation"
            or protocol.get("selection_parent_sha256") != old_protocol.get("selection_parent_sha256")
            or protocol.get("aruba") != old_protocol.get("aruba")
            or protocol["protocol_id"] not in record_path.parts):
        raise ValueError("SwitchBot source and destination release conditions differ")
    module_name = "src/behavior_pattern_mining/evaluation/switchbot_formal_inputs.py"
    old_module = origin_release_path.parent / "source" / module_name
    current_module = Path(__file__)
    if _verification_ast(old_module) != _verification_ast(current_module):
        raise ValueError("SwitchBot verification implementation changed between releases")
    old_files, new_files = origin["payload"]["files"], release["payload"]["files"]
    names = REUSE_DEPENDENCIES - {module_name}
    if any(name not in old_files or name not in new_files or old_files[name] != new_files[name]
           for name in names):
        raise ValueError("SwitchBot preparation code changed between releases")
    verify(input_dir, origin_record_path, origin)
    if record_path.exists():
        return verify(input_dir, record_path, release)
    record = json.loads(origin_record_path.read_text(encoding="utf-8"))
    record.update(release=release["sha256"], reused_from_release=origin["sha256"],
                  reused_verification_sha256=sha256(origin_record_path))
    record_path.parent.mkdir(parents=True, exist_ok=True)
    with record_path.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return verify(input_dir, record_path, release)
