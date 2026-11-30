"""Build score-only invocations for verified downstream Aruba generation."""
from pathlib import Path
import sys

import streamlit as st

from app.aruba_154_generation import _launch
from app.downstream_progress import generation_complete, verified_release
from app.formal_controls import PREPARATION_ERRORS, refresh_at_finish
from app.run_activity import lock_in_use
from app.utils import redact_text
from src.behavior_pattern_mining.generation_release import read_json


def scoring_command(release, settings, inputs, generated, protocol):
    """Bind scoring to the same input and release as generation."""
    evaluation = settings["evaluation"]
    manifest = settings["formal_selection"][0]
    destination = (Path(settings["model_results_root"]) / protocol["protocol_id"] /
                   release.name / f"evaluation{evaluation.removeprefix('評価')}_154days")
    prepared = read_json(inputs / "input_preparation_154.json")
    k, h = prepared["n_states"], prepared["hamming_threshold"]
    run_ids = protocol["run_ids"]
    patterns = generated / f"llm_sequences_modes_{k}_{h}_154days_{run_ids[0]}.json"
    script = "evaluate_adl_correspondence.py" if evaluation == "評価5" else "evaluate_8_frequency_stratified_adl_consistency.py"
    command = [sys.executable, "-I", "-B", "-u", str(release / "source/scripts" / script),
               "--best-condition-manifest", str(manifest), "--state-series", prepared["state_series"],
               "--labeled-casas", prepared["source"], "--patterns-proposed", str(patterns),
               "--output-dir", str(destination), "--runs", str(len(run_ids)),
               "--match-mode", protocol["aruba"]["match_mode"]]
    if evaluation == "評価5":
        baselines = destination.with_name(destination.name + "_baselines")
        command += ["--state-definition", prepared["state_table"], "--enable-fp-growth-baseline",
                    "--no-use-baseline-cache", "--baseline-cache-dir", str(baselines / "cache")]
        for kind in ("frequency", "rule-light", "rule-medium", "rule-strong"):
            command += [f"--patterns-{kind}", str(baselines / f"{kind}.json")]
    else:
        command += ["--analysis-scope", "proposed_154days", "--days", "154",
                    "--n-states", str(k), "--hamming-threshold", str(h), "--frequency-band-mode", "both",
                    "--min-overlap-ratio-for-true-label", str(protocol["aruba"]["min_overlap_ratio_for_true_label"]),
                    "--max-skip-duration-minutes", "1.0"]
    return command, destination


def render_scoring(repo, release, settings, inputs, generated, plans, generation_lock):
    st.markdown("#### 評価・採点")
    if not plans or not generation_complete(plans):
        st.caption("パターン生成が正常完了すると、評価・採点に進めます。")
        return
    try:
        protocol = verified_release(release)["payload"]["protocol"]
        command, destination = scoring_command(release, settings, inputs, generated, protocol)
    except PREPARATION_ERRORS as exc:
        st.warning(redact_text(str(exc)))
        return
    evaluation = settings["evaluation"]
    st.session_state[f"results_{evaluation}"] = [destination]
    lock = release / f"evaluation{evaluation.removeprefix('評価')}_154_scoring.lock"
    log = lock.with_suffix(".log")
    markers = [destination / "evaluation5_summary.json"] if evaluation == "評価5" else [
        destination / band / "evaluation8_summary.json" for band in ("tertile", "fixed")
    ]
    running = lock_in_use(lock)
    complete = all(path.is_file() for path in markers)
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
                 disabled=settings["dry_run"] or running or has_outputs or lock_in_use(generation_lock)):
        try:
            _launch(command, repo, release, lock, log, activity=((evaluation,), "採点"))
            st.rerun()
        except PREPARATION_ERRORS as exc:
            st.error(redact_text(str(exc)))
