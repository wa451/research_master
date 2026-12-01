"""Build score-only invocations for verified downstream Aruba generation."""
from pathlib import Path
import re
import sys

import streamlit as st

from app.aruba_154_generation import _launch
from app.downstream_progress import check_plans, generation_complete, verified_release
from app.formal_controls import PREPARATION_ERRORS, refresh_at_finish
from app.run_activity import lock_in_use
from app.utils import redact_text
from src.behavior_pattern_mining.generation_release import read_json
from scripts.run_saved_pattern_scoring import command as offline_command


def shared_baseline_manifest(repo, prepared):
    condition = f"aruba_154_{prepared['n_states']}_{prepared['hamming_threshold']}"
    return repo / "results/offline_baselines/evaluation5" / condition / "baseline_manifest.json"


def scoring_command(release, settings, inputs, generated, protocol, *, repo=None, generation_release=None):
    """Bind scoring to the same input and release as generation."""
    evaluation = settings["evaluation"]
    repo = repo or Path(__file__).resolve().parents[1]
    manifest = settings["formal_selection"][0]
    destination = (Path(settings["model_results_root"]) / protocol["protocol_id"] /
                   release.name / f"evaluation{evaluation.removeprefix('評価')}_154days_offline")
    prepared = read_json(inputs / "input_preparation_154.json")
    k, h = prepared["n_states"], prepared["hamming_threshold"]
    run_ids = protocol["run_ids"]
    patterns = generated / f"llm_sequences_modes_{k}_{h}_154days_{run_ids[0]}.json"
    command = [
               "--best-condition-manifest", str(manifest), "--state-series", prepared["state_series"],
               "--labeled-casas", prepared["source"], "--patterns-proposed", str(patterns),
               "--runs", str(len(run_ids)),
               "--match-mode", protocol["aruba"]["match_mode"]]
    if evaluation == "評価5":
        baselines = destination.with_name("evaluation5_154days_baselines")
        manifest = shared_baseline_manifest(repo, prepared)
        command += ["--state-definition", prepared["state_table"], "--enable-fp-growth-baseline"]
        if manifest.is_file():
            command += ["--baseline-manifest", str(manifest)]
        else:
            command += ["--baseline-cache-dir", str(baselines / "cache")]
            for kind in ("frequency", "rule-light", "rule-medium", "rule-strong"):
                command += [f"--patterns-{kind}", str(baselines / f"{kind}.json")]
    else:
        command += ["--analysis-scope", "proposed_154days", "--days", "154",
                    "--n-states", str(k), "--hamming-threshold", str(h), "--frequency-band-mode", "both",
                    "--min-overlap-ratio-for-true-label", str(protocol["aruba"]["min_overlap_ratio_for_true_label"]),
                    "--max-skip-duration-minutes", "1.0"]
    if generation_release is not None:
        command += ["--equivalent-evaluation5-release", str(release)]
    return offline_command(sys.executable, repo, evaluation.removeprefix("評価"),
                           generation_release or release, destination, command), destination


def find_evaluation8_generation(repo, frozen, condition):
    """Find a completed candidate. The CLI checks full equivalence before scoring."""
    for manifest in sorted((repo / "artifacts/evaluation8_opus55").glob("*/freeze_manifest.json")):
        release = manifest.parent
        domain = release / "evaluation8_opus55_v1"
        generated = domain / "results" / condition
        if not (generated / "generation_status.json").is_file():
            continue
        try:
            candidate = verified_release(release)
            if candidate["payload"]["files"] != frozen["payload"]["files"]:
                continue
            plans = check_plans(release, [("評価8の生成済み提案手法", generated, True)], frozen=candidate)
            if generation_complete(plans):
                return release, domain / "inputs" / condition, generated
        except PREPARATION_ERRORS:
            continue
    return None


def render_scoring(repo, release, settings, inputs, generated, plans, generation_lock):
    st.markdown("#### 評価・採点")
    evaluation = settings["evaluation"]
    generated_ready = bool(plans and generation_complete(plans))
    if not (inputs / "input_preparation_154.json").is_file():
        st.info("154日版の入力準備記録がありません。")
        return
    generation_release = None
    try:
        frozen = verified_release(release)
        protocol = frozen["payload"]["protocol"]
        if not generated_ready and evaluation == "評価5" and protocol["protocol_id"] == "evaluation5_opus55_v1":
            source = find_evaluation8_generation(repo, frozen, inputs.name)
            if source is not None:
                generation_release, inputs, generated = source
                generated_ready = True
                st.caption(f"評価8の保存済み5 runを参照。採点時に評価5の契約と照合します。{generation_release.name[:12]}")
        command, destination = scoring_command(
            release, settings, inputs, generated, protocol, repo=repo, generation_release=generation_release,
        )
    except PREPARATION_ERRORS as exc:
        st.warning(redact_text(str(exc)))
        return
    if not generated_ready:
        st.caption("生成完了記録または必要なパターンが揃っていません。")
    st.session_state[f"results_{evaluation}"] = [destination]
    lock = repo / "output/dashboard_activity/locks" / f"{release.name}_{evaluation}_154_scoring.lock"
    log = lock.with_suffix(".log")
    markers = [destination / "evaluation5_summary.json"] if evaluation == "評価5" else [
        destination / band / "evaluation8_summary.json" for band in ("tertile", "fixed")
    ]
    st.code(str(destination), language="text")
    running = lock_in_use(lock)
    complete = ((destination / "offline_scoring_receipt.json").is_file()
                and all(path.is_file() for path in markers))
    missing_baselines = []
    if evaluation == "評価5" and "--baseline-manifest" in command:
        manifest = Path(command[command.index("--baseline-manifest") + 1])
        st.code(str(manifest), language="text")
        try:
            outputs = read_json(manifest)["outputs"]
            if not isinstance(outputs, dict) or len(outputs) != 7:
                raise ValueError("保存済みbaselineの記録には7手法が必要です。")
            missing_baselines = [method for method, item in outputs.items()
                                 if not (manifest.parent / item["path"]).is_file()]
        except PREPARATION_ERRORS as exc:
            missing_baselines = [redact_text(str(exc))]
    elif evaluation == "評価5":
        baselines = destination.with_name("evaluation5_154days_baselines")
        st.code(str(baselines), language="text")
        missing_baselines = [name for name in ("frequency", "rule-light", "rule-medium", "rule-strong")
                             if not (baselines / f"{name}.json").is_file()]
        for method in ("fp_growth", "fp_growth_filtered", "transition_probability"):
            cache_name = re.compile(rf"evaluation5_{method}_[0-9a-f]{{16}}\.csv")
            if not any(path.is_file() and cache_name.fullmatch(path.name)
                       for path in (baselines / "cache").glob(f"evaluation5_{method}_*.csv")):
                missing_baselines.append(method)
    if missing_baselines:
        st.warning("保存済みbaselineが不足しています: " + ", ".join(missing_baselines))
    has_outputs = destination.is_dir() and any(destination.iterdir())
    if running:
        refresh_at_finish(lock)
        st.caption("採点中です。「実行管理」で状況を確認できます。")
    elif complete:
        st.success("採点結果を保存済みです。「結果」から確認できます。")
    elif has_outputs:
        st.warning("採点先に途中の結果があります。「実行管理」でログと出力を確認してください。")
    with st.expander("採点条件とコマンド"):
        from app.command_builder import command_preview
        st.code(command_preview(command), language="bash")
    if st.button("評価・採点のみを実行", key=f"aruba154_score_{evaluation}",
                 disabled=settings["dry_run"] or not generated_ready or running or destination.exists()
                 or bool(missing_baselines) or lock_in_use(generation_lock)):
        try:
            _launch(command, repo, release, lock, log, activity=((evaluation,), "採点"), target=destination)
            st.rerun()
        except PREPARATION_ERRORS as exc:
            st.error(redact_text(str(exc)))

    if log.is_file():
        from app.evaluation7_formal import _tail_log

        with st.expander("採点ログ"):
            st.code(_tail_log(log), language="text")
