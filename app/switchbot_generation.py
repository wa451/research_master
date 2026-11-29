"""Dashboard controls for verified SwitchBot generation."""
from pathlib import Path
import os
import subprocess
import sys

import streamlit as st

from app.aruba_154_generation import _launch, _run_offline, _running
from app.evaluation7_selection import RELEASE_PATH
from app.utils import redact_text
from scripts.prepare_downstream_release import prepare
from src.behavior_pattern_mining.generation_release import read_json, sha256


def render(repo: Path, settings: dict):
    st.markdown("### SwitchBotのパターン生成")
    st.caption("評価7の選定条件と学習側入力を検証し、5 run × 4時間帯を生成します。")
    if settings["model_id"] != "us.openai.gpt-6.2-sol":
        st.info("GPT-6.2 Solを選択してください。")
        return
    if st.button("SwitchBot用releaseを準備", key="switchbot_release"):
        try:
            st.success(f"凍結済みrelease  {prepare(repo).name}")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    workspace = repo / "artifacts/downstream_gpt62_sol"
    runner = repo / "scripts/run_switchbot_generation.py"
    extractor = repo / "src/behavior_pattern_mining/llm/pattern_extractor.py"
    parallel_module = repo / "src/behavior_pattern_mining/llm/parallel_generation.py"
    choices = sorted((path.parent for path in workspace.glob("*/freeze_manifest.json")
                      if (path.parent / "source/scripts/run_switchbot_generation.py").is_file()
                      and sha256(path.parent / "source/scripts/run_switchbot_generation.py") == sha256(runner)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/parallel_generation.py") == sha256(parallel_module)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/pattern_extractor.py") == sha256(extractor)),
                     key=lambda path: path.stat().st_mtime, reverse=True)
    if not choices:
        return
    release = st.selectbox("SwitchBotの下流release", choices, format_func=lambda path: path.name, key="switchbot_id")
    inputs = repo / RELEASE_PATH / "evaluation7_gpt62_sol_v1/prepared_switchbot_15_0"
    if (inputs / "preparation.json").is_file():
        preparation = read_json(inputs / "preparation.json")
        split = preparation["split"]
        st.caption(f"入力  {inputs} · 学習 {split['train_start']} 〜 {split['train_end_exclusive']}")
    root = release / "downstream_gpt62_sol_v1"
    verification = root / "inputs/switchbot_input_verification.json"
    results = root / "results/switchbot_15_0"
    lock = results.parent / "generation.lock"
    running = _running(lock)
    command = [sys.executable, "-I", "-B", "-u", str(release / "source/scripts/run_switchbot_generation.py"),
               "--inputs", str(inputs), "--verification", str(verification), "--results", str(results)]
    candidates = [path for path in workspace.glob("*/downstream_gpt62_sol_v1/inputs/switchbot_input_verification.json")
                  if path.parents[2] != release]
    if candidates and not verification.exists():
        origin = st.selectbox("再利用するSwitchBot入力検証", candidates,
                              format_func=lambda path: path.parents[2].name, key="switchbot_reuse_source")
        if st.button("検証済みSwitchBot入力を再利用", disabled=running, key="switchbot_reuse"):
            try:
                st.success(_run_offline(command + ["--stage", "reuse-input", "--origin-release",
                                                    str(origin.parents[2] / "freeze_manifest.json"),
                                                    "--origin-verification", str(origin)], repo, release))
                st.rerun()
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                st.error(redact_text(str(exc)))
    if st.button("SwitchBot入力を再構築して検証", disabled=running, key="switchbot_verify"):
        try:
            _launch(command + ["--stage", "verify-input"], repo, release, lock,
                    release / "switchbot_verification.log", pass_lock=True)
            st.rerun()
        except (OSError, RuntimeError) as exc:
            st.error(redact_text(str(exc)))
    st.write("処理中" if running else ("入力検証記録あり" if verification.is_file() else "入力検証未完了"))
    if st.button("SwitchBotの生成契約と20要求を準備", disabled=running or not verification.exists(), key="switchbot_prepare"):
        try:
            st.success(_run_offline(command + ["--stage", "prepare"], repo, release))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    if st.button("SwitchBotのdry-run", disabled=running, key="switchbot_dry"):
        try:
            st.success(_run_offline(command + ["--stage", "dry-run"], repo, release))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    if running and st.button("SwitchBotの新規送信を停止", key="switchbot_stop"):
        (results.parent / "stop.request").touch()
        st.info("送信中の要求の保存を待ちます。")
    st.write(f"GPT-6.2 Sol · release {release.name} · 20要求")
    st.write(f"保存先  {results}")
    with st.form("switchbot_start"):
        workers = st.number_input("同時並列実行数", min_value=1, max_value=4, value=1, step=1)
        confirmed = st.checkbox("この生成プロセスでの有料API送信を許可する")
        code = st.text_input(f"release IDの末尾8文字  {release.name[-8:]}")
        submitted = st.form_submit_button("SwitchBotの生成のみを開始・再開", disabled=running or settings["dry_run"])
    if submitted:
        if not confirmed or code.strip() != release.name[-8:] or os.environ.get("BPM_EVALUATION7_OFFLINE") == "1":
            st.error("有料送信の許可とrelease IDの確認が必要です。")
        else:
            try:
                _run_offline(command + ["--stage", "dry-run"], repo, release)
                _launch(command + ["--stage", "run", "--confirm-release", release.name, "--workers", str(workers)], repo, release,
                        lock, release / "switchbot_generation.log", send=True)
                st.rerun()
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                st.error(redact_text(str(exc)))
    plan = results / "generation_plan.json"
    if plan.is_file():
        try:
            rows = []
            for cell in read_json(plan)["cells"]:
                group = f"run{cell['run']}_state_transition_{cell['time_band']}"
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
    for name in ("switchbot_verification.log", "switchbot_generation.log"):
        log = release / name
        if log.is_file():
            with st.expander(name):
                st.code(redact_text("\n".join(log.read_text(encoding="utf-8").splitlines()[-60:])))
