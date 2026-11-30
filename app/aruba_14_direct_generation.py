"""Dashboard controls for 14-day Full direct-log generation."""
from pathlib import Path
import sys

import streamlit as st

from app.aruba_154_generation import _running, prepare_plan, render_downstream_generation
from app.downstream_progress import render_plan_status
from app.formal_controls import prepare_action, release_picker
from scripts.prepare_downstream_release import prepare, protocol_paths
from src.behavior_pattern_mining.generation_release import read_json, sha256


def render(repo: Path, settings: dict):
    st.markdown("### 14日・Full LLM単独のパターン生成")
    st.caption("評価7の選定条件と検証済み状態表を使用し、5 run × 4時間帯を生成します。")
    model_id = settings["model_id"]
    try:
        _, workspace_relative, namespace = protocol_paths(model_id, settings.get("evaluation"))
    except ValueError:
        st.info("GPT-6.2 SolまたはClaude Opus 5.5を選択してください。")
        return
    manifest, k, h = settings["formal_selection"]
    st.caption(f"K={k}、h={h} · GPT-6.2 Solの正式選定manifest: {manifest}")
    condition = f"aruba_14_direct_{k}_{h}"
    workspace = repo / workspace_relative
    runner = repo / "scripts/run_aruba_14_direct_generation.py"
    parallel_module = repo / "src/behavior_pattern_mining/llm/parallel_generation.py"
    choices = sorted((path.parent for path in workspace.glob("*/freeze_manifest.json")
                      if (path.parent / "source/scripts/run_aruba_14_direct_generation.py").is_file()
                      and sha256(path.parent / "source/scripts/run_aruba_14_direct_generation.py") == sha256(runner)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/parallel_generation.py") == sha256(parallel_module)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/direct_log_extractor.py")
                      == sha256(repo / "src/behavior_pattern_mining/llm/direct_log_extractor.py")),
                     key=lambda path: ((path / f"{namespace}/results/{condition}/generation_plan.json").is_file(),
                                       path.stat().st_mtime), reverse=True)
    release = release_picker(choices, "direct14_id")
    if release is None:
        prepare_action("direct14_release", lambda: prepare(repo, model_id, settings.get("evaluation")))
        return
    namespace = read_json(release / "freeze_manifest.json")["payload"]["protocol"]["protocol_id"]
    results = release / f"{namespace}/results/{condition}"
    plans = render_plan_status(release, [("LLM単独", results, False)])
    lock = results.parent / "generation.lock"
    running = _running(lock)
    command = [sys.executable, "-I", "-B", "-u", str(release / "source/scripts/run_aruba_14_direct_generation.py"),
               "--selection", str(manifest), "--results", str(results)]
    prepare_action("direct14_prepare", lambda: prepare_plan(command, repo, release),
                   ready=bool(plans), busy=running)
    render_downstream_generation(command, repo, release, lock, release / "generation_14_direct.log",
                                 settings, plans, running, results, "direct14",
                                 (("評価6",), "パターン生成・14日・Full LLM単独"))
