"""Dashboard controls for the two 14-day Strict generation methods."""
from pathlib import Path
import os
import subprocess
import sys

import streamlit as st

from app.aruba_154_generation import _launch, _run_offline, _running
from app.evaluation7_selection import MANIFEST_PATH
from app.downstream_progress import render_plan_status, render_progress
from app.utils import redact_text
from scripts.prepare_downstream_release import prepare
from src.behavior_pattern_mining.generation_release import sha256


def render(repo: Path, settings: dict):
    st.markdown("### 14日・Strictのパターン生成")
    st.caption("検証済みの状態表・STNを使い、提案手法とLLM単独を各5 run × 4時間帯で生成します。")
    if settings["model_id"] != "us.openai.gpt-6.2-sol":
        st.info("GPT-6.2 Solを選択してください。")
        return
    workspace = repo / "artifacts/downstream_gpt62_sol"
    runner = repo / "scripts/run_aruba_14_strict_generation.py"
    generator = repo / "scripts/run_evaluation6_strict_ablation.py"
    parallel_module = repo / "src/behavior_pattern_mining/llm/parallel_generation.py"
    choices = sorted((path.parent for path in workspace.glob("*/freeze_manifest.json")
                      if (path.parent / "source/scripts/run_aruba_14_strict_generation.py").is_file()
                      and sha256(path.parent / "source/scripts/run_aruba_14_strict_generation.py") == sha256(runner)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/parallel_generation.py") == sha256(parallel_module)
                      and sha256(path.parent / "source/scripts/run_evaluation6_strict_ablation.py") == sha256(generator)),
                     key=lambda path: ((path / "downstream_gpt62_sol_v1/results/aruba_14_strict_15_0/proposed/generation_plan.json").is_file()
                                       and (path / "downstream_gpt62_sol_v1/results/aruba_14_strict_15_0/llm_only/generation_plan.json").is_file(),
                                       path.stat().st_mtime), reverse=True)
    if choices:
        st.info("対応するreleaseが見つかりました。選択したreleaseを下で確認します。")
    if st.button("Strict用releaseを準備", key="strict14_release"):
        try:
            st.success(f"凍結済みrelease  {prepare(repo).name}")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    if not choices:
        return
    release = st.selectbox("Strictの下流release", choices, format_func=lambda path: path.name, key="strict14_id")
    results = release / "downstream_gpt62_sol_v1/results/aruba_14_strict_15_0"
    plans = render_plan_status(release, [("提案手法", results / "proposed", False),
                                         ("LLM単独", results / "llm_only", False)])
    lock = results.parent / "generation.lock"
    running = _running(lock)
    command = [sys.executable, "-I", "-B", "-u", str(release / "source/scripts/run_aruba_14_strict_generation.py"),
               "--selection", str(repo / MANIFEST_PATH), "--results", str(results)]
    if st.button("Strictの生成契約と40要求を準備", disabled=running, key="strict14_prepare"):
        try:
            st.success(_run_offline(command + ["--stage", "prepare"], repo, release))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    if st.button("Strictのdry-run", disabled=running, key="strict14_dry"):
        try:
            st.success(_run_offline(command + ["--stage", "dry-run"], repo, release))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    if running and st.button("Strictの新規送信を停止", key="strict14_stop"):
        (results.parent / "stop.request").touch()
        st.info("送信中の要求の保存を待ちます。")
    st.write(f"GPT-6.2 Sol · release {release.name} · 14日 · 40要求")
    st.write(f"保存先  {results}")
    with st.form("strict14_start"):
        st.caption("開始・再開時はチェックと末尾8文字を入力し、下の開始ボタンで確定します。")
        workers = st.number_input("同時並列実行数", min_value=1, max_value=4, value=1, step=1)
        confirmed = st.checkbox("この生成プロセスでの有料API送信を許可する")
        code = st.text_input(f"release IDの末尾8文字  {release.name[-8:]}")
        submitted = st.form_submit_button("Strictの生成のみを開始・再開", disabled=running or settings["dry_run"])
    if submitted:
        if not confirmed or code.strip() != release.name[-8:] or os.environ.get("BPM_EVALUATION7_OFFLINE") == "1":
            st.error("有料送信の許可とrelease IDの確認が必要です。")
        else:
            try:
                _run_offline(command + ["--stage", "dry-run"], repo, release)
                _launch(command + ["--stage", "run", "--confirm-release", release.name, "--workers", str(workers)], repo, release,
                        lock, release / "generation_14_strict.log", send=True)
                st.rerun()
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                st.error(redact_text(str(exc)))
    if plans:
        render_progress(plans, lock, release / "generation_14_strict.log")
