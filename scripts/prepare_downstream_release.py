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

SOL_MODEL = "us.openai.gpt-6.2-sol"
OPUS_MODEL = "us.anthropic.claude-opus-5-5"
MODEL_PROTOCOLS = {
    SOL_MODEL: {"default": ("configs/downstream_gpt62_sol.json", Path("artifacts/downstream_gpt62_sol"),
                             "downstream_gpt62_sol_v1")},
    OPUS_MODEL: {
        f"評価{number}": (f"configs/evaluation{number}_opus55.json", Path(f"artifacts/evaluation{number}_opus55"),
                           f"evaluation{number}_opus55_v1")
        for number in (5, 6, 8, 10)
    },
}
SOURCES = ("app", "src", "scripts", "tests", "configs", "prompts", "experiment_config.py",
           "pyproject.toml", "uv.lock", "master-research-dashboard.app")


def protocol_paths(model: str, evaluation: str | None = None):
    choices = MODEL_PROTOCOLS.get(model)
    if not choices:
        raise ValueError("unsupported downstream model")
    scope = evaluation if evaluation in choices else "default"
    if scope not in choices:
        raise ValueError("this Opus protocol is not enabled for the selected evaluation")
    return choices[scope]


def prepare(repo: Path, model: str = SOL_MODEL, evaluation: str | None = None) -> Path:
    repo = repo.resolve()
    protocol_path, workspace_relative, _ = protocol_paths(model, evaluation)
    workspace = repo / workspace_relative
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
        release = snapshot_manifest(source, protocol_path, head)
        protocol = release["payload"]["protocol"]
        if protocol.get("release_scope") != "downstream_generation":
            raise ValueError("unexpected downstream release scope")
        parent_dir = repo / "artifacts/evaluation7_gpt62_sol" / protocol["selection_parent_sha256"]
        parent = check_release(parent_dir / "freeze_manifest.json", parent_dir / "source")
        if parent["sha256"] != protocol["selection_parent_sha256"]:
            raise ValueError("selection parent digest mismatch")
        if parent["payload"]["protocol"].get("models") != ["us.openai.gpt-6.2-sol"]:
            raise ValueError("downstream release must reference the GPT-6.2 Sol selection release")
        for key in ("runtime", "transport", "run_ids", "time_bands", "aruba"):
            if protocol.get(key) != parent["payload"]["protocol"].get(key):
                raise ValueError(f"downstream and selection release conditions differ: {key}")
        if protocol.get("models") != [model]:
            raise ValueError("downstream protocol model differs from the requested release")
        authority = protocol.get("selection_authority", {})
        if (authority.get("model", SOL_MODEL) != SOL_MODEL
                or model == OPUS_MODEL and authority.get("opus_results_may_select_downstream_condition") is not False):
            raise ValueError("downstream K/h authority must remain GPT-6.2 Sol")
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
