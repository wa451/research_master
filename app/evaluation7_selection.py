"""Read the completed GPT-6.2 Sol selection through its frozen verifier."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

RELEASE_ID = "d243a2b55c528bf367c8b356c97330deb72a4f3c439ad4f48abf88f43cc16806"
RELEASE_PATH = Path("artifacts/evaluation7_gpt62_sol") / RELEASE_ID
MANIFEST_PATH = (RELEASE_PATH / "source/results/gpt-6.2-sol/evaluation7_gpt62_sol_v1/"
                 "7_param_search_14d_5runs_individual_holdout/evaluation7_best_condition_manifest.json")


def verified_selection(root: Path) -> tuple[Path, int, int]:
    """Fail closed if any selection, frozen source, or completion input differs."""
    root = Path(root).resolve()
    directory = root / RELEASE_PATH
    manifest = root / MANIFEST_PATH
    verifier = """
import sys
sys.path.insert(0, sys.argv[1])
from src.behavior_pattern_mining.generation_release import active_release
from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_completion
from src.behavior_pattern_mining.llm.formal_generation import validate_selection_manifest
release = active_release()
validate_selection_manifest(sys.argv[2], release)
validate_completion(sys.argv[2], release)
"""
    env = {key: value for key, value in os.environ.items() if not key.startswith(("BPM_", "BEDROCK_", "PYTHON"))}
    env.update(BPM_GENERATION_RELEASE=str(directory / "freeze_manifest.json"), BPM_ALLOW_EXTERNAL_API="0",
               LLM_PROVIDER="bedrock", BEDROCK_MODEL_ID="us.openai.gpt-6.2-sol", AWS_REGION="us-east-2",
               AWS_EC2_METADATA_DISABLED="true")
    completed = subprocess.run([sys.executable, "-I", "-B", "-c", verifier, str(directory / "source"), str(manifest)],
                               cwd=directory / "source", env=env, capture_output=True, text=True, timeout=120)
    if completed.returncode:
        details = completed.stderr.strip().splitlines()
        reason = details[-1] if details else f"検証プロセスが終了コード {completed.returncode} で停止しました"
        raise ValueError(f"評価7の正式選定を検証できません: {reason}")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    return manifest, int(data["K"]), int(data["h"])
