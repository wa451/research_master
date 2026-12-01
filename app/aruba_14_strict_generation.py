"""Dashboard controls for the two 14-day Strict generation methods."""
from pathlib import Path
import sys

import streamlit as st

from app.aruba_6_scoring import render_scoring_end
from app.aruba_154_generation import _launch, _running, prepare_plan, render_downstream_generation
from app.downstream_progress import generation_complete, render_plan_status
from app.formal_controls import PREPARATION_ERRORS, prepare_action, refresh_at_finish, release_picker
from app.utils import redact_text
from scripts.run_saved_pattern_scoring import command as offline_command
from scripts.prepare_downstream_release import prepare, protocol_paths
from src.behavior_pattern_mining.generation_release import read_json, sha256


def render(repo: Path, settings: dict):
    st.markdown("### 14日・Strictのパターン生成")
    st.caption("検証済みの状態表・STNを使い、提案手法とLLM単独を各5 run × 4時間帯で生成します。")
    model_id = settings["model_id"]
    try:
        _, workspace_relative, namespace = protocol_paths(model_id, settings.get("evaluation"))
    except ValueError:
        st.info("GPT-6.2 SolまたはClaude Opus 5.5を選択してください。")
        return
    manifest, k, h = settings["formal_selection"]
    st.caption(f"K={k}、h={h} · GPT-6.2 Solの正式選定manifest: {manifest}")
    condition = f"aruba_14_strict_{k}_{h}"
    workspace = repo / workspace_relative
    runner = repo / "scripts/run_aruba_14_strict_generation.py"
    generator = repo / "scripts/run_evaluation6_strict_ablation.py"
    parallel_module = repo / "src/behavior_pattern_mining/llm/parallel_generation.py"
    choices = sorted((path.parent for path in workspace.glob("*/freeze_manifest.json")
                      if (path.parent / "source/scripts/run_aruba_14_strict_generation.py").is_file()
                      and sha256(path.parent / "source/scripts/run_aruba_14_strict_generation.py") == sha256(runner)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/parallel_generation.py") == sha256(parallel_module)
                      and sha256(path.parent / "source/scripts/run_evaluation6_strict_ablation.py") == sha256(generator)),
                     key=lambda path: ((path / f"{namespace}/results/{condition}/proposed/generation_plan.json").is_file()
                                       and (path / f"{namespace}/results/{condition}/llm_only/generation_plan.json").is_file(),
                                       path.stat().st_mtime), reverse=True)
    release = release_picker(choices, "strict14_id")
    if release is None:
        prepare_action("strict14_release", lambda: prepare(repo, model_id, settings.get("evaluation")))
        return
    namespace = read_json(release / "freeze_manifest.json")["payload"]["protocol"]["protocol_id"]
    results = release / f"{namespace}/results/{condition}"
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

    st.markdown("#### 評価・採点")
    end_policy, blocker = render_scoring_end(repo, manifest, key="strict14_end_policy")
    destination = (Path(settings["model_results_root"]) / namespace / release.name
                   / f"evaluation6_strict_14days_{end_policy}")
    st.session_state["results_評価6"] = [destination]
    st.code(str(destination), language="text")
    score_lock = repo / "output/dashboard_activity/locks" / f"{release.name}_eval6_strict_scoring.lock"
    active = _running(score_lock)
    complete = (destination / "offline_scoring_receipt.json").is_file()
    if active:
        refresh_at_finish(score_lock)
        st.info("採点中です。「実行管理」で状況を確認できます。")
    elif complete:
        st.success("Strictの採点結果を保存済みです。")
    elif not generation_complete(plans):
        st.info("Strictの両手法で5 runの生成完了が必要です。")
    elif destination.exists():
        st.warning("採点先に途中の出力があります。「実行管理」のログを確認してください。")
    if blocker:
        st.warning(redact_text(blocker))
    if st.button("評価・採点のみを実行", key="strict14_score",
                 disabled=settings["dry_run"] or active or running or destination.exists() or blocker is not None
                 or not generation_complete(plans)):
        score_command = offline_command(sys.executable, repo, "6-strict", release, destination, [
            "--end-policy", end_policy, "--best-condition-manifest", str(manifest), "--saved-strict-dir", str(results),
        ])
        try:
            _launch(score_command, repo, release, score_lock, score_lock.with_suffix(".log"),
                    activity=(("評価6",), "Strict採点"), target=destination)
            st.rerun()
        except PREPARATION_ERRORS as exc:
            st.error(redact_text(str(exc)))
