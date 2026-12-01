"""Dashboard controls for 14-day Full direct-log generation."""
from pathlib import Path
import sys

import streamlit as st

from app.aruba_6_scoring import render_scoring_end
from app.aruba_154_generation import _launch, _running, prepare_plan, render_downstream_generation
from app.downstream_progress import generation_complete, render_plan_status
from app.evaluation7_selection import RELEASE_PATH
from app.formal_controls import PREPARATION_ERRORS, prepare_action, refresh_at_finish, release_picker
from app.utils import redact_text
from scripts.run_saved_pattern_scoring import command as offline_command
from src.behavior_pattern_mining.evaluation.evaluation7_formal import MODEL, MODEL_PROTOCOLS, condition_name
from scripts.prepare_downstream_release import prepare, protocol_paths
from src.behavior_pattern_mining.generation_release import read_json, sha256


def saved_full_proposals(repo, model, k, h):
    protocol_id, _, workspace = MODEL_PROTOCOLS[model]
    condition = condition_name(k, h)
    if model == MODEL:
        candidates = [repo / RELEASE_PATH]
    else:
        candidates = sorted(path.parent for path in (repo / workspace).glob("*/ready.json"))
    ready = []
    for origin in candidates:
        output = origin / protocol_id / "results" / condition
        if not all((output / f"llm_sequences_modes_{k}_{h}_14days_{run}.json").is_file()
                   for run in range(1, 6)):
            continue
        if model != MODEL:
            try:
                status = read_json(output / "generation_status.json")
            except (OSError, ValueError):
                continue
            if (status.get("model") != model or status.get("method") != "proposed"
                    or status.get("condition") != {"K": k, "h": h, "days": 14}
                    or status.get("expected_runs") != list(range(1, 6))
                    or status.get("generation_complete") is not True
                    or status.get("processing_complete") is not True or status.get("failures")):
                continue
        ready.append(origin)
    return ready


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

    st.markdown("#### Fullの評価・採点")
    protocol_id, _, _ = MODEL_PROTOCOLS[model_id]
    condition7 = condition_name(k, h)
    filename = f"llm_sequences_modes_{k}_{h}_14days_1.json"
    candidates = saved_full_proposals(repo, model_id, k, h)
    if not candidates:
        st.info("同一モデル・選定K/hの保存済みFull提案手法がありません。")
        if model_id != MODEL:
            st.caption("評価7の同じモデルで、選定K/hの5 runが完了すると採点できます。")
        st.caption(f"LLM単独の生成完了: {'5/5 run' if generation_complete(plans) else '未確認'}")
        return
    origin = st.selectbox("Full提案手法の評価7 release", candidates, format_func=lambda path: path.name)
    base = origin / protocol_id
    proposed = base / "results" / condition7
    end_policy, blocker = render_scoring_end(repo, manifest, key="full14_end_policy")
    destination = (Path(settings["model_results_root"]) / namespace / release.name
                   / f"evaluation6_full_14days_{origin.name}_{end_policy}")
    score_lock = repo / "output/dashboard_activity/locks" / f"{release.name}_{origin.name}_full.lock"
    active = _running(score_lock)
    st.code(str(destination), language="text")
    if active:
        refresh_at_finish(score_lock)
        st.info("採点中です。")
    elif (destination / "offline_scoring_receipt.json").is_file():
        st.success("Fullの採点結果を保存済みです。")
        st.session_state["results_評価6"] = [destination]
    elif destination.exists():
        st.warning("採点ログで途中の出力を確認してください。")
    if blocker:
        st.warning(redact_text(blocker))
    if st.button("評価・採点のみを実行", key="full14_score",
                 disabled=settings["dry_run"] or active or running or destination.exists() or blocker is not None
                 or not generation_complete(plans)):
        score_command = offline_command(sys.executable, repo, "6-full", release, destination, [
            "--end-policy", end_policy, "--best-condition-manifest", str(manifest), "--saved-proposed-release", str(origin),
            "--patterns-proposed", str(proposed / filename), "--patterns-direct", str(results / "1.json"),
            "--state-series", str(base / "inputs" / condition7 / "state_series.csv"),
            "--labeled-casas", str(repo / "new_labeled_data/aruba.txt"), "--runs", "5",
        ])
        try:
            _launch(score_command, repo, release, score_lock, score_lock.with_suffix(".log"),
                    activity=(("評価6",), "Full採点"), target=destination)
            st.rerun()
        except PREPARATION_ERRORS as exc:
            st.error(redact_text(str(exc)))
