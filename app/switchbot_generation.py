"""Dashboard controls for verified SwitchBot generation."""
from pathlib import Path
from hashlib import sha256 as hash_bytes
import subprocess
import sys

import streamlit as st

from scripts.run_saved_pattern_scoring import command as offline_command

from app.aruba_154_generation import _launch, _run_offline, _running, prepare_plan, render_downstream_generation
from app.formal_controls import prepare_action, refresh_at_finish
from app.downstream_progress import render_plan_status
from app.evaluation7_formal import _tail_log
from app.utils import redact_text
from scripts.prepare_downstream_release import MODEL_PROTOCOLS, prepare, protocol_paths
from src.behavior_pattern_mining.generation_release import read_json, sha256


def render(repo: Path, settings: dict):
    st.markdown("### SwitchBotのパターン生成")
    st.caption("評価7の選定条件と学習側入力を検証し、5 run × 4時間帯を生成します。")
    model_id = settings["model_id"]
    try:
        _, workspace_relative, namespace = protocol_paths(model_id, settings.get("evaluation"))
    except ValueError:
        st.info("GPT-6.2 SolまたはClaude Opus 5.5を選択してください。")
        return
    manifest, k, h = settings["formal_selection"]
    st.caption(f"K={k}、h={h} · GPT-6.2 Solの正式選定manifest: {manifest}")
    workspace = repo / workspace_relative
    inputs = (repo / settings["output_dir"]).resolve()
    snapshot = (repo / settings["snapshot"]).resolve()
    token = hash_bytes((str(snapshot) + "\0" + str(inputs)).encode()).hexdigest()[:16]
    runner = repo / "scripts/run_switchbot_generation.py"
    extractor = repo / "src/behavior_pattern_mining/llm/pattern_extractor.py"
    parallel_module = repo / "src/behavior_pattern_mining/llm/parallel_generation.py"
    choices = sorted((path.parent for path in workspace.glob("*/freeze_manifest.json")
                      if (path.parent / "source/scripts/run_switchbot_generation.py").is_file()
                      and sha256(path.parent / "source/scripts/run_switchbot_generation.py") == sha256(runner)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/parallel_generation.py") == sha256(parallel_module)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/pattern_extractor.py") == sha256(extractor)),
                     key=lambda path: ((path / namespace / "results" / f"switchbot_{token}" / "patterns/generation_plan.json").is_file(), path.stat().st_mtime), reverse=True)
    preparation_file = inputs / "preparation.json"
    if not preparation_file.is_file():
        st.warning("次の操作　上の「前処理」を実行してください。")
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
    st.caption(f"学習期間　{split['train_start']} 〜 {split['train_end_exclusive']}（終了日の手前まで）")
    if not choices:
        prepare_action("switchbot_release", lambda: prepare(repo, model_id, settings.get("evaluation")))
        return
    with st.expander("実験条件の詳細"):
        release = st.selectbox("凍結済みの実験条件", choices, format_func=lambda path: path.name, key="switchbot_id")
        st.code(str(inputs), language="text")
    # Isolate generation records by both snapshot and prepared-input directory.
    namespace = read_json(release / "freeze_manifest.json")["payload"]["protocol"]["protocol_id"]
    root = release / namespace
    verification = root / "inputs" / f"switchbot_{token}_verification.json"
    results = root / "results" / f"switchbot_{token}" / "patterns"
    plans = render_plan_status(release, [("提案手法", results, True)])
    lock = results.parent / "generation.lock"
    running = _running(lock)
    command = [sys.executable, "-I", "-B", "-u", str(release / "source/scripts/run_switchbot_generation.py"),
               "--inputs", str(inputs), "--verification", str(verification), "--results", str(results)]
    source_workspaces = {values[1] for scopes in MODEL_PROTOCOLS.values() for values in scopes.values()}
    candidates = [path for candidate_workspace in source_workspaces
                  for path in (repo / candidate_workspace).glob(f"*/*/inputs/switchbot_{token}_verification.json")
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
    if not verification.is_file() and st.button(
        "SwitchBot入力を再構築して検証", disabled=running, key="switchbot_verify", type="primary",
    ):
        try:
            _launch(command + ["--stage", "verify-input"], repo, release, lock,
                    release / "switchbot_verification.log", pass_lock=True,
                    activity=(("評価10",), "入力の検証"))
            st.rerun()
        except (OSError, RuntimeError) as exc:
            st.error(redact_text(str(exc)))
    if running and not plans:
        refresh_at_finish(lock)
        st.caption("入力を検証中です。「実行管理」で状況を確認できます。")
    if verification.is_file():
        prepare_action("switchbot_prepare", lambda: prepare_plan(command, repo, release),
                       ready=bool(plans), busy=running)
    render_downstream_generation(command, repo, release, lock, release / "switchbot_generation.log",
                                 settings, plans, running, results, "switchbot",
                                 (("評価10",), "パターン生成・SwitchBot"))
    verification_log = release / "switchbot_verification.log"
    if verification_log.is_file():
        with st.expander(verification_log.name):
            st.code(_tail_log(verification_log), language="text")


def render_saved_scoring(repo: Path, settings: dict):
    st.markdown("#### 保存済みパターンの評価・採点")
    _, workspace, namespace = protocol_paths(settings["model_id"], settings.get("evaluation"))
    choices = []
    for status in (repo / workspace).glob(f"*/{namespace}/results/switchbot_*/patterns/generation_status.json"):
        try:
            payload = read_json(status)
            if (payload.get("model") != settings["model_id"] or payload.get("generation_complete") is not True
                    or payload.get("processing_complete") is not True or payload.get("failures")):
                continue
            generated = status.parent
            release = status.parents[4]
            verification = status.parents[3] / "inputs" / f"{generated.parent.name}_verification.json"
            inputs = Path(read_json(verification)["input_dir"])
            choices.append((release, inputs, verification, generated))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if not choices:
        st.info("このモデルの入力検証記録と完了済みパターンが揃っていません。")
        return
    release, inputs, verification, results = st.selectbox(
        "保存済みSwitchBotパターン", sorted(choices, reverse=True),
        format_func=lambda choice: f"{choice[1].name} · {choice[0].name[:12]}",
        key="switchbot_saved_scoring",
    )
    st.caption(f"前処理 {inputs} · 5 run")
    running = _running(results.parent / "generation.lock")
    scoring_dir = (repo / settings["results_dir"]).resolve() / release.name / "offline_scoring"
    st.session_state["results_評価10"] = [scoring_dir]
    destination_id = hash_bytes(str(scoring_dir).encode()).hexdigest()
    eval_lock = repo / "output/dashboard_activity/locks" / f"switchbot-scoring-{destination_id}.lock"
    evaluating = _running(eval_lock)
    has_score = (scoring_dir / "offline_scoring_receipt.json").is_file()
    st.code(str(scoring_dir), language="text")
    if evaluating:
        refresh_at_finish(eval_lock)
        st.caption("採点中です。「実行管理」で状況を確認できます。")
    elif has_score:
        st.caption("選択した保存先に評価結果があります。結果と入力条件を確認してください。")
    elif scoring_dir.exists():
        st.warning("途中の出力があります。採点ログを確認してください。")
    if st.button("評価・採点のみを実行", disabled=running or evaluating or scoring_dir.exists() or settings["dry_run"], key="switchbot_evaluate_formal"):
        evaluate_command = offline_command(sys.executable, repo, "10", release, scoring_dir, [
            "--inputs", str(inputs), "--verification", str(verification), "--generated", str(results),
            "--method", settings["method"],
        ])
        try:
            _launch(evaluate_command, repo, release, eval_lock, eval_lock.with_suffix(".log"),
                    activity=(("評価10",), "採点"), target=scoring_dir)
            st.rerun()
        except (OSError, RuntimeError) as exc:
            st.error(redact_text(str(exc)))
    log = eval_lock.with_suffix(".log")
    if log.is_file():
        with st.expander("採点ログ"):
            st.code(_tail_log(log), language="text")
