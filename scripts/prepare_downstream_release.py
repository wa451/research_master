#!/usr/bin/env python3
"""Freeze an offline downstream generation release linked to Evaluation 7."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock
from src.behavior_pattern_mining.generation_release import check_release, snapshot_manifest

PROTOCOL = "configs/downstream_gpt62_sol.json"
WORKSPACE = Path("artifacts/downstream_gpt62_sol")
SOURCES = ("app", "src", "scripts", "tests", "configs", "prompts", "experiment_config.py",
           "pyproject.toml", "uv.lock", "master-research-dashboard.app")


def prepare(repo: Path) -> Path:
    repo = repo.resolve()
    workspace = repo / WORKSPACE
    workspace.mkdir(parents=True, exist_ok=True)
    with exclusive_lock(workspace / "prepare.lock"), tempfile.TemporaryDirectory(dir=workspace) as temporary:
        temporary = Path(temporary)
        source = temporary / "source"
        source.mkdir()
        head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        with subprocess.Popen(["git", "-C", str(repo), "archive", head, *SOURCES], stdout=subprocess.PIPE) as process:
            with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
                archive.extractall(source, filter="data")
            if process.wait():
                raise RuntimeError("failed to snapshot the committed generation source")
        release = snapshot_manifest(source, PROTOCOL, head)
        protocol = release["payload"]["protocol"]
        if protocol.get("release_scope") != "downstream_generation":
            raise ValueError("unexpected downstream release scope")
        parent_dir = repo / "artifacts/evaluation7_gpt62_sol" / protocol["selection_parent_sha256"]
        parent = check_release(parent_dir / "freeze_manifest.json", parent_dir / "source")
        if parent["sha256"] != protocol["selection_parent_sha256"]:
            raise ValueError("selection parent digest mismatch")
        for key in ("models", "runtime", "transport", "run_ids", "time_bands", "aruba"):
            if protocol.get(key) != parent["payload"]["protocol"].get(key):
                raise ValueError(f"downstream and selection release conditions differ: {key}")
        manifest = temporary / "freeze_manifest.json"
        manifest.write_text(json.dumps(release, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        check_release(manifest, source)
        destination = workspace / release["sha256"]
        if destination.exists():
            existing = check_release(destination / "freeze_manifest.json", destination / "source")
            if existing != release:
                raise ValueError("existing downstream release differs")
            return destination
        temporary.rename(destination)
        return destination


if __name__ == "__main__":
    print(prepare(ROOT))
