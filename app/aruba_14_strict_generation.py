"""Dashboard controls for the two 14-day Strict generation methods."""
from pathlib import Path
import sys

import streamlit as st

from app.aruba_154_generation import _running, prepare_plan, render_downstream_generation
from app.downstream_progress import render_plan_status
from app.formal_controls import prepare_action, release_picker
from scripts.prepare_downstream_release import prepare
from src.behavior_pattern_mining.generation_release import sha256


def render(repo: Path, settings: dict):
    st.markdown("### 14日・Strictのパターン生成")
    st.caption("検証済みの状態表・STNを使い、提案手法とLLM単独を各5 run × 4時間帯で生成します。")
    if settings["model_id"] != "us.openai.gpt-6.2-sol":
        st.info("GPT-6.2 Solを選択してください。")
        return
    manifest, k, h = settings["formal_selection"]
    condition = f"aruba_14_strict_{k}_{h}"
    workspace = repo / "artifacts/downstream_gpt62_sol"
    runner = repo / "scripts/run_aruba_14_strict_generation.py"
    generator = repo / "scripts/run_evaluation6_strict_ablation.py"
    parallel_module = repo / "src/behavior_pattern_mining/llm/parallel_generation.py"
    choices = sorted((path.parent for path in workspace.glob("*/freeze_manifest.json")
                      if (path.parent / "source/scripts/run_aruba_14_strict_generation.py").is_file()
                      and sha256(path.parent / "source/scripts/run_aruba_14_strict_generation.py") == sha256(runner)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/parallel_generation.py") == sha256(parallel_module)
                      and sha256(path.parent / "source/scripts/run_evaluation6_strict_ablation.py") == sha256(generator)),
                     key=lambda path: ((path / f"downstream_gpt62_sol_v1/results/{condition}/proposed/generation_plan.json").is_file()
                                       and (path / f"downstream_gpt62_sol_v1/results/{condition}/llm_only/generation_plan.json").is_file(),
                                       path.stat().st_mtime), reverse=True)
    release = release_picker(choices, "strict14_id")
    if release is None:
        prepare_action("strict14_release", lambda: prepare(repo))
        return
    results = release / f"downstream_gpt62_sol_v1/results/{condition}"
    plans = render_plan_status(release, [("提案手法", results / "proposed", False),
                                         ("LLM単独", results / "llm_only", False)])
    lock = results.parent / "generation.lock"
    running = _running(lock)
    command = [sys.executable, "-I", "-B", "-u", str(release / "source/scripts/run_aruba_14_strict_generation.py"),
               "--selection", str(manifest), "--results", str(results)]
    prepare_action("strict14_prepare", lambda: prepare_plan(command, repo, release),
                   ready=bool(plans), busy=running)
    render_downstream_generation(command, repo, release, lock, release / "generation_14_strict.log",
                                 settings, plans, running, results, "strict14",
                                 (("評価6",), "パターン生成・14日・Strict"))
