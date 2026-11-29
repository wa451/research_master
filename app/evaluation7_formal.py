"""Streamlit controls for the existing evaluation-7 generation-only CLI."""
from __future__ import annotations

from collections import Counter
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd
import streamlit as st

from app.command_builder import command_preview
from app.utils import redact_text
from src.behavior_pattern_mining.evaluation.evaluation7_formal import (
    MAX_WORKERS, MODEL, ORIGIN, WORKSPACE, data_root, exclusive_lock, prepare_release, protocol_of,
)
from src.behavior_pattern_mining.evaluation.evaluation7_monitor import Rates, expected_cost, ledger_progress
from src.behavior_pattern_mining.generation_release import read_json


def child_command(directory):
    return [sys.executable, "-I", "-B", "-u", str(directory / "source/scripts/run_evaluation7_generation_batch.py"),
            "--web-release", str(directory)]


def child_environment(directory, *, send=False):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("BPM_", "BEDROCK_", "PYTHON"))
           or key == "BPM_EVALUATION7_OFFLINE"}
    env.update(LLM_PROVIDER="bedrock", BEDROCK_MODEL_ID=MODEL, AWS_REGION="us-east-2",
               BEDROCK_MAX_TOKENS="8192", BPM_ALLOW_EXTERNAL_API="1" if send else "0",
               AWS_EC2_METADATA_DISABLED="true")
    if send:
        env["BPM_GENERATION_RELEASE"] = str(directory / "freeze_manifest.json")
    return env


def running(directory, *, workspace=False):
    lock = directory.parent / "generation.lock" if workspace else directory / "run.lock"
    try:
        with exclusive_lock(lock):
            return False
    except RuntimeError:
        return True


def verify_from_web(directory):
    command = child_command(directory) + ["--verify"]
    result = subprocess.run(command, cwd=directory / "source", env=child_environment(directory),
                            capture_output=True, text=True, timeout=120, check=False)
    log = redact_text(result.stdout + result.stderr)
    (directory / "verification.log").write_text(command_preview(command) + "\n" + log, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(log.strip() or f"凍結ソースの検証に失敗しました（終了コード {result.returncode}）。")
    return log


def launch_from_web(directory, release_id, workers, rates, budget):
    if os.environ.get("BPM_EVALUATION7_OFFLINE") == "1":
        raise RuntimeError("このダッシュボードは外部通信を使用しない設定で起動しています。")
    ready = read_json(directory / "ready.json")
    if ready["release"] != release_id or directory.name != release_id:
        raise ValueError("正式開始の確認が保存先のreleaseと一致しません。")
    with exclusive_lock(directory.parent / "generation.lock") as workspace_lock, \
            exclusive_lock(directory / "run.lock") as descriptor:
        (directory / "stop.request").unlink(missing_ok=True)
        command = child_command(directory) + ["--lock-fd", str(descriptor), "--workspace-lock-fd", str(workspace_lock),
                                              "--confirm-release", release_id,
                                              "--workers", str(workers), "--rates", *(str(v) for v in vars(rates).values())]
        if budget is not None:
            command += ["--budget", str(budget)]
        with (directory / "generation.log").open("a", encoding="utf-8") as log:
            log.write("\n$ " + command_preview(command) + "\n")
            log.flush()
            subprocess.Popen(command, cwd=directory / "source", env=child_environment(directory, send=True),
                             stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             pass_fds=(descriptor, workspace_lock), start_new_session=True)


def scoring_running(directory):
    try:
        with exclusive_lock(directory / "scoring.lock"):
            return False
    except RuntimeError:
        return True


def launch_scoring(directory):
    command = [sys.executable, "-B", "-u", str(Path(__file__).resolve().parents[1] /
               "scripts/run_evaluation7_formal_scoring.py"), "--release", str(directory), "--execute"]
    with exclusive_lock(directory / "scoring.lock") as descriptor:
        command += ["--lock-fd", str(descriptor)]
        with (directory / "scoring.log").open("a", encoding="utf-8") as log:
            log.write("\n$ " + command_preview(command) + "\n")
            log.flush()
            subprocess.Popen(command, cwd=Path(__file__).resolve().parents[1],
                             env=child_environment(directory), stdin=subprocess.DEVNULL,
                             stdout=log, stderr=subprocess.STDOUT, pass_fds=(descriptor,),
                             start_new_session=True)


@st.fragment(run_every=3)
def render_formal_scoring(directory, release, dry_run):
    st.markdown("### 評価7本体とK・h選定")
    st.caption("Day 15–154のvalidationを使い、28条件×5 runを9カテゴリ集合F1で比較します。"
               " Day 155–220は選定に使用しません。")
    status_path = directory / "batch_status.json"
    status = read_json(status_path) if status_path.exists() else {}
    active = scoring_running(directory)
    ready = status.get("generation_complete") is True and status.get("release") == release["sha256"]
    namespace = protocol_of(release)["protocol_id"]
    output = (directory / "source/results/gpt-6.2-sol" / namespace /
              "7_param_search_14d_5runs_individual_holdout")
    completion = output / "evaluation7_completion.json"
    st.caption(f"選定結果の保存先  {output}")
    if active:
        st.info("評価7本体を実行中です。ブラウザを閉じても処理は継続します。")
    elif completion.exists():
        st.success("評価7の完了記録が保存されています。")
        manifest = output / "evaluation7_best_condition_manifest.json"
        if manifest.exists():
            selected = read_json(manifest)
            st.write(f"選定結果  K={selected['K']}、h={selected['h']}")
            st.caption(f"選定manifest  {manifest}")
    elif output.exists() and any(output.iterdir()):
        st.error("評価出力が途中まで保存されています。再実行前にログと出力を確認してください。")
    elif not ready:
        st.warning("正式生成560件の正常完了が必要です。")
    elif dry_run:
        st.info("dry-run中です。評価7本体は実行されません。")
    if st.button("評価7本体を実行してK・hを選定", key=f"eval7_score_{directory.name}",
                 disabled=active or not ready or dry_run or (output.exists() and any(output.iterdir()))):
        try:
            launch_scoring(directory)
            st.rerun(scope="fragment")
        except (OSError, ValueError, RuntimeError) as exc:
            st.error(redact_text(str(exc)))
    log = directory / "scoring.log"
    if log.exists():
        with st.expander("評価7本体の実行ログ"):
            st.code(_tail_log(log), language="text")


def _tail_log(path):
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - 12_000))
        return redact_text(stream.read().decode("utf-8", errors="replace"))


@st.fragment(run_every=2)
def _render_progress(directory, release, plan, rates, previous_running):
    is_running = running(directory)
    if is_running != previous_running:
        st.rerun()
    status_path = directory / "batch_status.json"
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
    cols = st.columns(6)
    for col, (label, value) in zip(cols, (
        ("未実行", counts["未実行"]), ("実行中", counts["実行中"]), ("正常完了", success),
        ("うち空結果", counts["空結果"]), ("失敗", counts["失敗"]),
        ("pending", sum(row["pending"] for row in rows)),
    )):
        col.metric(label, value)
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
            "全560件が正常完了しました。" if status["generation_complete"] else "すべて処理済みですが、形式失敗が残っています。"
        )
    elif status.get("state") in {"cancelled", "budget"}:
        label = "中断" if status["state"] == "cancelled" else "概算予算に到達"
        st.warning(f"{label}により新規送信を停止しました。")
    with st.expander("条件別・run別・時間帯別の内訳と実行ログ"):
        frame = pd.DataFrame(rows)
        for title, columns in (("条件別", ["K", "h"]), ("run別", ["run"]), ("時間帯別", ["時間帯"])):
            st.caption(title)
            st.dataframe(frame.groupby([*columns, "状態"]).size().unstack(fill_value=0).reset_index(),
                         hide_index=True, width="stretch")
        st.caption("要求単位")
        st.dataframe(frame, hide_index=True, width="stretch")
        log = directory / "generation.log"
        if log.is_file():
            st.code(_tail_log(log), language="text")


def render_formal_generation(repo: Path, settings: dict):
    st.markdown("### 評価7の正式パターン生成")
    st.caption("Aruba・個別センサ・平滑化5秒・学習14日。K=10,15,20,25,30,35,40 × h=0,1,2,3 × 5 run × 4時間帯。")
    st.caption("GPT-6.2 Sol · us-east-2 · temperature未指定 · 最大出力8,192トークン。処理はパターンの生成と保存までです。")
    if settings["model_id"] != MODEL:
        st.info("実行LLMモデルに GPT-6.2 Sol を選択すると正式生成を準備できます。")
        return
    workspace = repo / WORKSPACE
    reuse = st.checkbox("ハッシュ検証済みの既存前処理を再利用", value=True, key="eval7_formal_reuse")
    if st.button("前処理を検証して正式release・560要求を準備", disabled=not reuse, key="eval7_formal_prepare"):
        try:
            with st.spinner("ソースと28条件の前処理・プロンプトを照合しています"):
                prepared = prepare_release(repo)
                verify_from_web(prepared)
            st.success(f"準備・凍結ソースの検証完了  {prepared.name}")
        except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    choices = sorted(workspace.glob("*/ready.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    if not choices:
        st.info(f"再利用元  {ORIGIN}。準備ボタンで外部APIを使わずに検証します。")
        return
    ids = [path.parent.name for path in choices]
    selected = st.selectbox("正式release", ids, key="eval7_formal_release")
    directory = workspace / selected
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
    st.success(f"前処理を再利用  状態表 {ready['state_tables']} · 状態系列 {ready['state_series']} · "
               f"STN {ready['networks']} · プロンプト {ready['prompts']}。準備済みの要求 {ready['requests']} 件。")
    st.caption(f"保存先  {directory}")
    st.caption("正式生成の実行時にreleaseと台帳を再照合します。採点・評価・K/h選定・下流生成は別工程です。")
    workers = st.slider("同時並列実行数（1は順次実行）", 1, MAX_WORKERS, 1, key="eval7_formal_workers")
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
    if st.button("凍結コード・560要求・保存済み台帳を検証（dry-run）", disabled=is_running, key="eval7_formal_verify"):
        try:
            with st.spinner("外部APIを使わずに凍結ソースから検証しています"):
                st.success(verify_from_web(directory).strip())
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    verification_log = directory / "verification.log"
    if verification_log.is_file():
        with st.expander("最新のオフライン検証ログ"):
            st.code(_tail_log(verification_log), language="text")
    offline = os.environ.get("BPM_EVALUATION7_OFFLINE") == "1"
    sending_disabled = settings["dry_run"] or offline
    another_release_running = not is_running and running(directory, workspace=True)
    if another_release_running:
        st.info("評価7の別のreleaseを生成中です。")
    if sending_disabled:
        st.info("外部APIへの送信は無効です。準備と検証を実施できます。")
    with st.form(f"eval7_formal_confirm_{selected}", clear_on_submit=True):
        st.markdown("#### 有料の正式生成を開始・再開")
        st.caption(f"今回の並列数 {workers}。処理中のAWSリクエストは中断後もAWS側で継続する場合があります。")
        confirmation = st.checkbox("上の条件・保存先・費用を確認し、このreleaseの有料Bedrock送信を許可する",
                                   disabled=sending_disabled)
        code = st.text_input(f"確認のためrelease ID末尾8文字を入力  {selected[-8:]}", disabled=sending_disabled)
        submitted = st.form_submit_button("生成のみを開始・再開", disabled=is_running or another_release_running or sending_disabled)
        if submitted:
            if sending_disabled or not confirmation or code.strip() != selected[-8:]:
                st.error("送信許可を選択し、表示されたrelease IDの末尾を入力してください。")
            else:
                try:
                    launch_from_web(directory, selected, workers, rates, limit or None)
                    st.rerun()
                except (OSError, ValueError, RuntimeError) as exc:
                    st.error(redact_text(str(exc)))
    render_formal_scoring(directory, release, settings["dry_run"])
    try:
        _render_progress(directory, release, plan, rates, is_running)
    except (OSError, KeyError, ValueError) as exc:
        st.error(f"進捗台帳を読めません: {redact_text(str(exc))}")
