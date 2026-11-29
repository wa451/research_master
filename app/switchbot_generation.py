"""Dashboard controls for verified SwitchBot generation."""
from pathlib import Path
from hashlib import sha256 as hash_bytes
import os
import subprocess
import sys

import streamlit as st

from app.aruba_154_generation import _launch, _run_offline, _running
from app.downstream_progress import render_plan_status, render_progress
from app.utils import redact_text
from scripts.prepare_downstream_release import prepare
from src.behavior_pattern_mining.generation_release import read_json, sha256


def render(repo: Path, settings: dict):
    st.markdown("### SwitchBotのパターン生成")
    st.caption("評価7の選定条件と学習側入力を検証し、5 run × 4時間帯を生成します。")
    if settings["model_id"] != "us.openai.gpt-6.2-sol":
        st.info("GPT-6.2 Solを選択してください。")
        return
    workspace = repo / "artifacts/downstream_gpt62_sol"
    inputs = (repo / settings["output_dir"]).resolve()
    snapshot = (repo / settings["snapshot"]).resolve()
    token = hash_bytes((str(snapshot) + "\0" + str(inputs)).encode()).hexdigest()[:16]
    runner = repo / "scripts/run_switchbot_generation.py"
    extractor = repo / "src/behavior_pattern_mining/llm/pattern_extractor.py"
    parallel_module = repo / "src/behavior_pattern_mining/llm/parallel_generation.py"
    choices = sorted((path.parent for path in workspace.glob("*/freeze_manifest.json")
                      if (path.parent / "source/scripts/run_switchbot_generation.py").is_file()
                      and (path.parent / "source/scripts/evaluate_10_formal_generation.py").is_file()
                      and sha256(path.parent / "source/scripts/evaluate_10_formal_generation.py") == sha256(repo / "scripts/evaluate_10_formal_generation.py")
                      and sha256(path.parent / "source/scripts/run_switchbot_generation.py") == sha256(runner)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/parallel_generation.py") == sha256(parallel_module)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/pattern_extractor.py") == sha256(extractor)),
                     key=lambda path: ((path / "downstream_gpt62_sol_v1/results" / f"switchbot_{token}" / "patterns/generation_plan.json").is_file(), path.stat().st_mtime), reverse=True)
    if choices:
        st.info("対応するreleaseが見つかりました。選択したreleaseを下で確認します。")
    if st.button("SwitchBot用releaseを準備", key="switchbot_release"):
        try:
            st.success(f"凍結済みrelease  {prepare(repo).name}")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    if not choices:
        return
    release = st.selectbox("SwitchBotの下流release", choices, format_func=lambda path: path.name, key="switchbot_id")
    preparation_file = inputs / "preparation.json"
    if not preparation_file.is_file():
        st.warning("選択したsnapshotの前処理は未作成です。下のステップ1で前処理を準備してください。")
        st.info("未完了: 前処理 → 入力再検証 → 20要求の契約準備 → dry-run。完了後に正式生成を開始できます。")
        st.button("SwitchBot入力を再構築して検証", disabled=True, key="switchbot_verify_missing")
        st.button("SwitchBotの生成契約と20要求を準備", disabled=True, key="switchbot_prepare_missing")
        st.button("SwitchBotのdry-run", disabled=True, key="switchbot_dry_missing")
        st.button("SwitchBotの生成のみを開始・再開", disabled=True, key="switchbot_start_missing")
        return
    try:
        preparation = read_json(preparation_file)
        prepared_snapshot = Path(preparation["snapshot"]["directory"]).resolve()
        if prepared_snapshot != snapshot:
            st.error("前処理のsnapshotが選択中のsnapshotと一致しません。別の中間成果物ディレクトリを指定してください。")
            return
        split = preparation["split"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        st.error(f"前処理を確認できません: {redact_text(str(exc))}")
        return
    st.caption(f"入力  {inputs} · 学習 {split['train_start']} 〜 {split['train_end_exclusive']}")
    # Isolate generation records by both snapshot and prepared-input directory.
    root = release / "downstream_gpt62_sol_v1"
    verification = root / "inputs" / f"switchbot_{token}_verification.json"
    results = root / "results" / f"switchbot_{token}" / "patterns"
    plans = render_plan_status(release, [("提案手法", results, True)])
    lock = results.parent / "generation.lock"
    running = _running(lock)
    command = [sys.executable, "-I", "-B", "-u", str(release / "source/scripts/run_switchbot_generation.py"),
               "--inputs", str(inputs), "--verification", str(verification), "--results", str(results)]
    candidates = [path for path in workspace.glob(f"*/downstream_gpt62_sol_v1/inputs/switchbot_{token}_verification.json")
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
    st.write("処理中" if running else ("入力検証記録あり。再検証後に再利用できます。" if verification.is_file() else "入力検証未完了"))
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
        st.caption("開始・再開時はチェックと末尾8文字を入力し、下の開始ボタンで確定します。")
        workers = st.number_input("同時並列実行数", min_value=1, max_value=4, value=1, step=1)
        confirmed = st.checkbox("この生成プロセスでの有料API送信を許可する")
        code = st.text_input(f"release IDの末尾8文字  {release.name[-8:]}")
        submitted = st.form_submit_button("SwitchBotの生成のみを開始・再開", disabled=running or settings["dry_run"] or not plans)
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
    if plans:
        render_progress(plans, lock, release / "switchbot_generation.log")
    eval_lock = results.parent / "evaluation.lock"
    evaluating = _running(eval_lock)
    status_file = results / "generation_status.json"
    try:
        status = read_json(status_file) if status_file.is_file() else {}
        completed = status.get("generation_complete") is True and status.get("processing_complete") is True and not status.get("failures")
    except (OSError, ValueError, TypeError):
        completed = False
    st.caption("評価本体は生成完了後、保存済みの5 runと要求記録を再検証してから実行します。")
    if st.button("生成結果を検証して評価10本体を実行", disabled=not completed or running or evaluating or settings["dry_run"], key="switchbot_evaluate_formal"):
        evaluate_command = [sys.executable, "-I", "-B", "-u", str(release / "source/scripts/evaluate_10_formal_generation.py"),
                            "--inputs", str(inputs), "--verification", str(verification), "--generated", str(results),
                            "--results", str((repo / settings["results_dir"]).resolve()), "--method", settings["method"]]
        try:
            _launch(evaluate_command, repo, release, eval_lock, release / "switchbot_evaluation.log")
            st.rerun()
        except (OSError, RuntimeError) as exc:
            st.error(redact_text(str(exc)))
    if evaluating:
        st.info("評価10本体を実行中です。")
    for name in ("switchbot_verification.log", "switchbot_evaluation.log"):
        log = release / name
        if log.is_file():
            with st.expander(name):
                st.code(redact_text("\n".join(log.read_text(encoding="utf-8").splitlines()[-60:])))
