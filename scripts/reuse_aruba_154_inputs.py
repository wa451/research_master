#!/usr/bin/env python3
"""Copy verified 154-day inputs into a newer frozen downstream release."""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import BANDS, NAME, verify_154_inputs
from src.behavior_pattern_mining.generation_release import active_release, check_release, sha256


def _preprocessing_ast(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    reusable_only = {"coalesce_adjacent_states", "prepare_154_inputs", "selected_14_preparation"}
    tree.body = [node for node in tree.body if not (
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in reusable_only
    )]
    return ast.dump(tree, include_attributes=False)


def reuse(origin_release_path, origin_inputs, destination, release):
    origin_release_path, origin_inputs, destination = map(
        lambda path: Path(path).resolve(), (origin_release_path, origin_inputs, destination)
    )
    destination_release_path = destination.parents[2]
    origin = check_release(origin_release_path, origin_release_path.parent / "source")
    old_protocol = origin["payload"]["protocol"]
    protocol = release["payload"]["protocol"]
    if (protocol.get("release_scope") != "downstream_generation"
            or old_protocol.get("release_scope") != "downstream_generation"
            or protocol.get("selection_parent_sha256") != old_protocol.get("selection_parent_sha256")
            or protocol.get("aruba") != old_protocol.get("aruba")):
        raise ValueError("154-day source and destination release conditions differ")
    if protocol["protocol_id"] not in destination.parts:
        raise ValueError("destination is outside the downstream protocol namespace")
    relevant_scripts = {"scripts/prepare_aruba_offline.py", "scripts/run_build_network_from_labeled_casas.py"}
    relevant_prefixes = tuple(
        f"src/behavior_pattern_mining/{directory}/"
        for directory in ("config", "data", "states", "network", "visualization")
    )
    relevant_modules = {"src/behavior_pattern_mining/evaluation/aruba_formal_inputs.py"}
    old_files, new_files = origin["payload"]["files"], release["payload"]["files"]
    unrelated = {"src/behavior_pattern_mining/llm/direct_log_extractor.py",
                 "src/behavior_pattern_mining/llm/pattern_extractor.py",
                 "src/behavior_pattern_mining/llm/parallel_generation.py",
                 "src/behavior_pattern_mining/evaluation/switchbot_formal_inputs.py"}
    names = {name for name in old_files.keys() | new_files.keys()
             if (name.startswith(relevant_prefixes) or name in relevant_scripts | relevant_modules)
             and name not in unrelated}
    for name in names:
        if old_files.get(name) == new_files.get(name):
            continue
        if (name == "src/behavior_pattern_mining/evaluation/aruba_formal_inputs.py"
                and _preprocessing_ast(origin_release_path.parent / "source" / name)
                == _preprocessing_ast(destination_release_path / "source" / name)):
            continue
        raise ValueError(f"154-day preparation code changed between releases: {name}")
    record = verify_154_inputs(origin_inputs, origin)
    if destination.exists():
        return verify_154_inputs(destination, release)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        temporary = Path(temporary)
        names = ["states.txt", "state_series.csv", *(f"state_transition_{band}.json" for band in BANDS)]
        files = dict(record["files"])
        for name in names:
            source = origin_inputs / name
            target = temporary / name
            shutil.copyfile(source, target)
            if sha256(target) != files.pop(str(source)):
                raise ValueError("154-day input changed during copy")
            files[str(destination / name)] = sha256(target)
        updated = {**record, "release": release["sha256"], "files": files,
                   "state_table": str(destination / "states.txt"),
                   "state_series": str(destination / "state_series.csv"),
                   "reused_from_release": origin["sha256"],
                   "reused_preparation_sha256": sha256(origin_inputs / NAME)}
        (temporary / NAME).write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.rename(destination)
    return verify_154_inputs(destination, release)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin-release", required=True, type=Path)
    parser.add_argument("--origin-inputs", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    release = active_release()
    if not release:
        raise ValueError("a frozen downstream release is required")
    record = reuse(args.origin_release, args.origin_inputs, args.output_dir, release)
    print(json.dumps({"release": record["release"], "reused_from_release": record["reused_from_release"]}))


if __name__ == "__main__":
    main()
