"""Dashboard controls for 14-day Full direct-log generation."""
from pathlib import Path
import os
import subprocess
import sys

import streamlit as st

from app.aruba_154_generation import _launch, _run_offline, _running
from app.evaluation7_selection import MANIFEST_PATH
from app.utils import redact_text
from scripts.prepare_downstream_release import prepare
from src.behavior_pattern_mining.generation_release import read_json, sha256


def render(repo: Path, settings: dict):
    st.markdown("### 14日・Full LLM単独のパターン生成")
    st.caption("評価7の選定条件と検証済み状態表を使用し、5 run × 4時間帯を生成します。")
    if settings["model_id"] != "us.openai.gpt-6.2-sol":
        st.info("GPT-6.2 Solを選択してください。")
        return
    if st.button("評価6用releaseを準備", key="direct14_release"):
        try:
            st.success(f"凍結済みrelease  {prepare(repo).name}")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    workspace = repo / "artifacts/downstream_gpt62_sol"
    runner = repo / "scripts/run_aruba_14_direct_generation.py"
    parallel_module = repo / "src/behavior_pattern_mining/llm/parallel_generation.py"
    choices = sorted((path.parent for path in workspace.glob("*/freeze_manifest.json")
                      if (path.parent / "source/scripts/run_aruba_14_direct_generation.py").is_file()
                      and sha256(path.parent / "source/scripts/run_aruba_14_direct_generation.py") == sha256(runner)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/parallel_generation.py") == sha256(parallel_module)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/direct_log_extractor.py")
                      == sha256(repo / "src/behavior_pattern_mining/llm/direct_log_extractor.py")),
                     key=lambda path: ((path / "downstream_gpt62_sol_v1/results/aruba_14_direct_15_0/generation_plan.json").is_file(),
                                       path.stat().st_mtime), reverse=True)
    if not choices:
        return
    release = st.selectbox("評価6の下流release", choices, format_func=lambda path: path.name, key="direct14_id")
    results = release / "downstream_gpt62_sol_v1/results/aruba_14_direct_15_0"
    lock = results.parent / "generation.lock"
    running = _running(lock)
    if running:
        st.info("同じreleaseの生成または検証が進行中です。進捗とログを確認してください。")
    command = [sys.executable, "-I", "-B", "-u", str(release / "source/scripts/run_aruba_14_direct_generation.py"),
               "--selection", str(repo / MANIFEST_PATH), "--results", str(results)]
    if st.button("LLM単独の生成契約と20要求を準備", disabled=running, key="direct14_prepare"):
        try:
            st.success(_run_offline(command + ["--stage", "prepare"], repo, release))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    if st.button("LLM単独のdry-run", disabled=running, key="direct14_dry"):
        try:
            st.success(_run_offline(command + ["--stage", "dry-run"], repo, release))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    if running and st.button("LLM単独の新規送信を停止", key="direct14_stop"):
        (results.parent / "stop.request").touch()
        st.info("送信中の要求の保存を待ちます。")
    st.write(f"GPT-6.2 Sol · release {release.name} · 14日 · 20要求")
    st.write(f"保存先  {results}")
    with st.form("direct14_start"):
        workers = st.number_input("同時並列実行数", min_value=1, max_value=4, value=1, step=1)
        confirmed = st.checkbox("この生成プロセスでの有料API送信を許可する")
        code = st.text_input(f"release IDの末尾8文字  {release.name[-8:]}")
        submitted = st.form_submit_button("LLM単独の生成のみを開始・再開", disabled=running or settings["dry_run"])
    if submitted:
        if not confirmed or code.strip() != release.name[-8:] or os.environ.get("BPM_EVALUATION7_OFFLINE") == "1":
            st.error("有料送信の許可とrelease IDの確認が必要です。")
        else:
            try:
                _run_offline(command + ["--stage", "dry-run"], repo, release)
                _launch(command + ["--stage", "run", "--confirm-release", release.name, "--workers", str(workers)], repo, release,
                        lock, release / "generation_14_direct.log", send=True)
                st.rerun()
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                st.error(redact_text(str(exc)))
    plan = results / "generation_plan.json"
    if plan.is_file():
        try:
            rows = []
            for cell in read_json(plan)["cells"]:
                group = f"run{cell['run']}_{cell['time_band']}"
                requests = results / "requests"
                responses = [read_json(path) for path in sorted(requests.glob(f"{group}_attempt*_response.json"))]
                state = "未実行"
                if responses:
                    last = responses[-1]
                    state = "失敗" if last.get("failure_class") else last.get("status", "不明")
                if (requests / f"{group}.pending").exists():
                    state = "送信中" if running else "pending"
                rows.append({"run": cell["run"], "時間帯": cell["time_band"], "状態": state, "試行": len(responses)})
            st.dataframe(rows, hide_index=True, width="stretch")
        except (OSError, ValueError, KeyError) as exc:
            st.error(redact_text(str(exc)))
    log = release / "generation_14_direct.log"
    if log.is_file():
        with st.expander("LLM単独の生成ログ"):
            st.code(redact_text("\n".join(log.read_text(encoding="utf-8").splitlines()[-60:])))
