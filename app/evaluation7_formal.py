"""Streamlit controls for the existing evaluation-7 generation-only CLI."""
from __future__ import annotations

from collections import Counter
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd
import streamlit as st

from app.activity_worker import launch_tracked
from app.command_builder import command_preview
from app.formal_controls import api_disabled, prepare_action, release_picker
from app.evaluation7_selection import RELEASE_PATH
from app.run_activity import lock_in_use
from app.utils import redact_text
from src.behavior_pattern_mining.evaluation.evaluation7_formal import (
    MAX_WORKERS, MODEL, OPUS_MODEL, OPUS_PRIORITY_CONDITION, MODEL_PROTOCOLS, data_root,
    exclusive_lock, prepare_release, protocol_of,
)
from src.behavior_pattern_mining.evaluation.evaluation7_monitor import Rates, expected_cost, ledger_progress
from src.behavior_pattern_mining.generation_release import read_json


def child_command(directory, *, priority=False):
    command = [sys.executable, "-I", "-B", "-u", str(directory / "source/scripts/run_evaluation7_generation_batch.py"),
               "--web-release", str(directory)]
    return [*command, "--priority-condition"] if priority else command


def child_environment(directory, *, send=False):
    release = read_json(directory / "freeze_manifest.json")
    model = protocol_of(release)["models"][0]
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("BPM_", "BEDROCK_", "PYTHON"))
           or key == "BPM_EVALUATION7_OFFLINE"}
    env.update(LLM_PROVIDER="bedrock", BEDROCK_MODEL_ID=model, AWS_REGION="us-east-2",
               BEDROCK_MAX_TOKENS="8192", BPM_ALLOW_EXTERNAL_API="1" if send else "0",
               AWS_EC2_METADATA_DISABLED="true")
    if send:
        env["BPM_GENERATION_RELEASE"] = str(directory / "freeze_manifest.json")
    return env


def running(directory, *, workspace=False):
    lock = directory.parent / "generation.lock" if workspace else directory / "run.lock"
    return lock_in_use(lock)


def verify_from_web(directory, *, priority=False):
    command = child_command(directory, priority=priority) + ["--verify"]
    result = subprocess.run(command, cwd=directory / "source", env=child_environment(directory),
                            capture_output=True, text=True, timeout=120, check=False)
    log = redact_text(result.stdout + result.stderr)
    (directory / "verification.log").write_text(command_preview(command) + "\n" + log, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(log.strip() or f"凍結ソースの検証に失敗しました（終了コード {result.returncode}）。")
    return log


def launch_from_web(directory, release_id, workers, rates, budget, *, priority=False):
    if os.environ.get("BPM_EVALUATION7_OFFLINE") == "1":
        raise RuntimeError("このダッシュボードは外部通信を使用しない設定で起動しています。")
    ready = read_json(directory / "ready.json")
    if ready["release"] != release_id or directory.name != release_id:
        raise ValueError("正式開始の確認が保存先のreleaseと一致しません。")
    with exclusive_lock(directory.parent / "generation.lock") as workspace_lock, \
            exclusive_lock(directory / "run.lock") as descriptor:
        (directory / "stop.request").unlink(missing_ok=True)
        command = child_command(directory, priority=priority) + [
            "--lock-fd", str(descriptor), "--workspace-lock-fd", str(workspace_lock),
            "--confirm-release", release_id, "--workers", str(workers), "--rates", *(str(v) for v in vars(rates).values()),
        ]
        if budget is not None:
            command += ["--budget", str(budget)]
        launch_tracked(directory.parents[2], command, cwd=directory / "source",
                       env=child_environment(directory, send=True), log=directory / "generation.log",
                       lock=directory / "run.lock", descriptors=(descriptor, workspace_lock),
                       evaluations=("評価7",), title="パターン生成", target=directory,
                       workers=workers, stop=directory / "stop.request")


def scoring_running(directory):
    return lock_in_use(directory / "scoring.lock")


def launch_scoring(directory):
    repo = Path(__file__).resolve().parents[1]
    command = [sys.executable, "-B", "-u", str(repo / "scripts/run_evaluation7_formal_scoring.py"),
               "--release", str(directory), "--execute"]
    lock = directory / "scoring.lock"
    with exclusive_lock(lock) as descriptor:
        command += ["--lock-fd", str(descriptor)]
        launch_tracked(repo, command, cwd=repo, env=child_environment(directory),
                       log=directory / "scoring.log", lock=lock, descriptors=(descriptor,),
                       evaluations=("評価7",), title="採点とK・h選定")


@st.fragment(run_every=3)
def render_formal_scoring(directory, release, dry_run):
    from scripts.run_saved_pattern_scoring import command as offline_command
    from src.behavior_pattern_mining.llm.result_paths import result_name_for_model

    repo = Path(__file__).resolve().parents[1]
    protocol = protocol_of(release)
    model = protocol["models"][0]
    official = model == MODEL
    st.markdown("### 保存済みパターンの評価・採点")
    st.caption("Day 15–154、28条件×5 run、9カテゴリ集合F1。"
               + (" Solが下流のK・hを選定します。" if official else " Opusの最適条件は参考値です。"))
    output = (repo / "results" / result_name_for_model(model) / protocol["protocol_id"]
              / directory.name / "evaluation7_offline")
    lock = repo / "output/dashboard_activity/locks" / f"{directory.name}_eval7_scoring.lock"
    log = lock.with_suffix(".log")
    active = lock_in_use(lock)
    status_path = directory / "batch_status.json"
    status = read_json(status_path) if status_path.is_file() else {}
    ready = (status.get("release") == release["sha256"] and status.get("model") == model
             and status.get("generation_complete") is True and status.get("processing_complete") is True
             and not status.get("failures"))
    st.code(str(output), language="text")
    if active:
        st.info("採点中です。")
    elif (output / "offline_scoring_receipt.json").is_file():
        st.success("採点結果を保存済みです。")
        st.session_state["results_評価7"] = [output]
    elif output.exists():
        st.warning("採点先に途中の出力があります。実行ログを確認してください。")
    elif not ready:
        st.info("全560要求の正常完了記録が必要です。")
    command = offline_command(sys.executable, repo, "7", directory, output, [])
    if st.button("評価・採点のみを実行", key=f"eval7_score_{directory.name}",
                 disabled=active or not ready or dry_run or output.exists() or running(directory)):
        try:
            lock.parent.mkdir(parents=True, exist_ok=True)
            with exclusive_lock(lock) as fd:
                launch_tracked(repo, command, cwd=repo, env=child_environment(directory),
                               log=log, lock=lock, descriptors=(fd,), evaluations=("評価7",),
                               title="採点", target=output)
            st.rerun(scope="fragment")
        except (OSError, ValueError, RuntimeError) as exc:
            st.error(redact_text(str(exc)))
    if log.is_file():
        with st.expander("採点ログ"):
            st.code(_tail_log(log), language="text")


def _tail_log(path):
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 12_000))
        return redact_text(stream.read().decode("utf-8", errors="replace"))


@st.fragment(run_every=2)
def _render_progress(directory, release, plan, rates, previous_running, priority=False):
    is_running = running(directory)
    if is_running != previous_running:
        st.rerun()
    status_path = directory / ("priority_batch_status.json" if priority else "batch_status.json")
    status = read_json(status_path) if status_path.is_file() else {}
    rates_path = directory / "rates.json"
    if rates_path.is_file():
        rates = Rates(**read_json(rates_path)["rates"])
    rows = ledger_progress(directory, release, plan, rates, running=is_running)
    counts = Counter(row["状態"] for row in rows)
    success = counts["正常"] + counts["空結果"]
    finished = success + counts["失敗"]
    st.markdown("#### 生成の進捗")
    st.progress(finished / len(rows), text=f"処理結果あり {finished} / {len(rows)} 要求")
    st.caption(" · ".join(f"{label} {value}" for label, value in (
        ("未実行", counts["未実行"]), ("実行中", counts["実行中"]), ("正常完了", success),
        ("うち空結果", counts["空結果"]), ("失敗", counts["失敗"]),
        ("pending", sum(row["pending"] for row in rows)),
    )))
    aggregates = {key: sum(row[key] for row in rows)
                  for key in ("attempts", "input_tokens", "output_tokens", "usd", "missing_usage")}
    st.caption(f"記録上の送信試行 {aggregates['attempts']:,} · 入力 {aggregates['input_tokens']:,} tokens · "
               f"出力 {aggregates['output_tokens']:,} tokens · 概算 {aggregates['usd']:,.2f} USD · "
               f"usageなしの試行 {aggregates['missing_usage']:,}")
    if is_running:
        st.info("中断を要求済みです。送信済み要求の応答と状態を可能な限り保存しています。"
                if (directory / "stop.request").exists() else "正式生成プロセスが動作中です。")
        if st.button("安全に中断", disabled=(directory / "stop.request").exists(), key=f"eval7_stop_{directory.name}"):
            (directory / "stop.request").touch()
            st.rerun(scope="fragment")
    elif status.get("state") == "running":
        st.warning("前回のプロセスが終了しています。再開前に台帳とpendingを検証してください。")
    elif status.get("error"):
        st.error(redact_text(status["error"]))
    elif status.get("processing_complete"):
        (st.success if status["generation_complete"] else st.warning)(
            f"選択範囲の全{len(rows)}件が正常完了しました。" if status["generation_complete"] else "すべて処理済みですが、形式失敗が残っています。"
        )
    elif status.get("state") in {"cancelled", "budget"}:
        label = "中断" if status["state"] == "cancelled" else "概算予算に到達"
        st.warning(f"{label}により新規送信を停止しました。")
    with st.expander("条件別・run別・時間帯別の内訳と実行ログ"):
        frame = pd.DataFrame(rows)
        groups = {"条件別": ["K", "h"], "run別": ["run"], "時間帯別": ["時間帯"]}
        group = st.selectbox("内訳", list(groups), key=f"eval7_usage_group_{directory.name}")
        columns = groups[group]
        outcomes = frame.groupby([*columns, "状態"]).size().unstack(fill_value=0)
        usage = frame.groupby(columns)[["attempts", "input_tokens", "output_tokens", "missing_usage", "usd"]].sum()
        st.dataframe(outcomes.join(usage).reset_index(), hide_index=True, width="stretch")
        st.caption("要求単位")
        st.dataframe(frame, hide_index=True, width="stretch")
        log = directory / "generation.log"
        if log.is_file():
            st.code(_tail_log(log), language="text")


def render_formal_generation(repo: Path, settings: dict):
    st.markdown("### 評価7の正式パターン生成")
    st.caption("Aruba・個別センサ・平滑化5秒・学習14日。K=10,15,20,25,30,35,40 × h=0,1,2,3 × 5 run × 4時間帯。")
    model = settings["model_id"]
    if model not in MODEL_PROTOCOLS:
        st.info("GPT-6.2 SolまたはClaude Opus 5.5を選択してください。")
        return
    st.caption(f"{model} · us-east-2 · temperature未指定 · 最大出力8,192トークン。生成と保存のみを行います。")
    if model == OPUS_MODEL:
        st.caption("Opusの結果は参考用です。下流評価のK・hを変更しません。")
    workspace = repo / MODEL_PROTOCOLS[model][2]
    choices = sorted((path.parent for path in workspace.glob("*/ready.json")),
                     key=lambda path: (path == repo / RELEASE_PATH, path.stat().st_mtime), reverse=True)
    directory = release_picker(choices, f"eval7_formal_release_{model}")

    def prepare_and_verify():
        prepared = prepare_release(repo, model)
        verify_from_web(prepared)

    if directory is None:
        st.caption("28条件の保存済み前処理を検証し、560要求分の実行準備を行います。")
        prepare_action("eval7_formal_prepare", prepare_and_verify)
        return
    selected = directory.name
    try:
        ready = read_json(directory / "ready.json")
        release = read_json(directory / "freeze_manifest.json")
        plan = read_json(data_root(directory, release) / "generation_plan.json")
        protocol = protocol_of(release)
        if ready["release"] != selected or release["sha256"] != selected or plan["release"] != selected:
            raise ValueError("準備記録とreleaseのIDが一致しません。")
    except (OSError, ValueError, KeyError) as exc:
        st.error(redact_text(str(exc)))
        return
    prepare_action("eval7_prepared", prepare_and_verify, ready=True)
    priority = False
    if model == OPUS_MODEL:
        runner = directory / "source/scripts/run_evaluation7_generation_batch.py"
        if runner.is_file() and '"--priority-condition"' in runner.read_text(encoding="utf-8"):
            priority = st.radio("生成する条件",
                                ["K=15、h=0のみ（20要求）", "全28条件を開始・再開"],
                                key=f"eval7_generation_scope_{selected}") == "K=15、h=0のみ（20要求）"
            st.caption("残り27条件は同じreleaseで全28条件を再開します。検証済みの完了条件は再送しません。")
        if priority:
            plan = {**plan, "cells": [cell for cell in plan["cells"]
                                      if (cell["K"], cell["h"]) == OPUS_PRIORITY_CONDITION]}
    with st.expander("前処理と保存先"):
        st.caption(f"再利用　状態表 {ready['state_tables']} · 状態系列 {ready['state_series']} · "
                   f"STN {ready['networks']} · プロンプト {ready['prompts']}")
        st.code(str(directory), language="text")
    workers = 1 if priority else st.slider(
        "同時に処理する条件数の上限", 1, MAX_WORKERS, 1, key="eval7_formal_workers",
        help="K・hの組を最大この数だけ並行処理します。並列数を増やすとAPIの利用枠に早く達する場合があります。")
    with st.expander("費用の前提と停止額"):
        a, b = st.columns(2)
        with a:
            short_input = st.number_input("入力 USD / 100万tokens", min_value=0.01, value=2.20, step=0.01)
            short_output = st.number_input("出力 USD / 100万tokens", min_value=0.01, value=11.00, step=0.01)
        with b:
            long_input = st.number_input("長文入力 USD / 100万tokens", min_value=0.01, value=4.40, step=0.01)
            long_output = st.number_input("長文出力 USD / 100万tokens", min_value=0.01, value=16.50, step=0.01)
        rates = Rates(short_input, short_output, long_input, long_output)
        assumed_output = st.number_input("想定出力tokens / 要求", 0, 8192, 1000)
        limit = st.number_input("概算停止額 USD（0なら指定なし）", min_value=0.0, value=0.0, step=1.0)
        st.caption("長文単価の境界は入力272,000 tokens超です。推定はキャッシュ割引を含みません。"
                   "並列実行中やusage未記録の要求があるため、停止額は請求額の上限にはなりません。")
    estimate = expected_cost(plan, rates, assumed_output, protocol["runtime"]["max_tokens"])
    st.caption(f"{estimate['requests']} 要求 · 入力概算 {estimate['input_tokens']:,} tokens · "
               f"想定出力 {assumed_output:,} tokens/件 · 最大出力 {protocol['runtime']['max_tokens']:,} tokens/件")
    st.caption(f"通常 {estimate['normal_usd']:,.2f} USD · 全件最大出力 {estimate['max_output_usd']:,.2f} USD · "
               f"全件を最大2試行と仮定 {estimate['two_attempts_usd']:,.2f} USD")
    is_running = running(directory)
    with st.expander("保存記録の再検証"):
        if st.button("オフラインで検証", disabled=is_running, key="eval7_formal_verify"):
            try:
                with st.spinner("保存済みの入力と応答を確認中"):
                    st.code(verify_from_web(directory, priority=priority).strip(), language="text")
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                st.error(redact_text(str(exc)))
        verification_log = directory / "verification.log"
        if verification_log.is_file():
            st.code(_tail_log(verification_log), language="text")
    sending_disabled = api_disabled(settings)
    status_path = directory / ("priority_batch_status.json" if priority else "batch_status.json")
    status = read_json(status_path) if status_path.is_file() else {}
    generated = (status.get("release") == selected and status.get("generation_complete") is True
                 and status.get("processing_complete") is True and not status.get("failures"))
    another_release_running = not is_running and running(directory, workspace=True)
    if another_release_running:
        st.info("評価7の別のreleaseを生成中です。")
    if sending_disabled:
        st.info("外部APIへの送信は無効です。準備と検証を実施できます。")
    if generated:
        st.success(f"選択範囲の{len(plan['cells'])}要求のパターン生成が完了しています。")
    else:
        with st.form(f"eval7_formal_confirm_{selected}", clear_on_submit=True):
            st.markdown("#### パターン生成")
            st.caption(f"並列条件数 {workers}。中断後は送信済みの応答を保存します。")
            confirmation = st.checkbox("実験条件と費用を確認し、有料API送信を許可する",
                                       disabled=sending_disabled)
            with st.expander("保存先と確認コード"):
                st.code(str(directory), language="text")
                code = st.text_input(f"確認コード　{selected[-8:]}", disabled=sending_disabled)
            submitted = st.form_submit_button("パターン生成のみを開始・再開", type="primary",
                                              disabled=is_running or another_release_running or sending_disabled)
            if submitted:
                if sending_disabled or not confirmation or code.strip() != selected[-8:]:
                    st.error("有料送信の許可と確認コードを入力してください。")
                else:
                    try:
                        launch_from_web(directory, selected, workers, rates, limit or None, priority=priority)
                        st.rerun()
                    except (OSError, ValueError, RuntimeError) as exc:
                        st.error(redact_text(str(exc)))
    render_formal_scoring(directory, release, settings["dry_run"])
    try:
        with st.expander("生成状況と実行ログ", expanded=is_running):
            _render_progress(directory, release, plan, rates, is_running, priority)
    except (OSError, KeyError, ValueError) as exc:
        st.error(f"進捗台帳を読めません: {redact_text(str(exc))}")
