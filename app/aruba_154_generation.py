"""Existing dashboard controls for the 154-day generation-only CLI."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import streamlit as st

from app.evaluation7_selection import RELEASE_PATH
from app.activity_worker import launch_tracked
from app.downstream_progress import render_plan_status, render_progress
from app.formal_controls import generation_confirmation, prepare_action, refresh_at_finish, release_picker
from app.run_activity import lock_in_use
from app.utils import redact_text
from scripts.prepare_downstream_release import MODEL_PROTOCOLS, prepare, protocol_paths
from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock
from src.behavior_pattern_mining.generation_release import read_json, sha256


def _environment(repo, release, *, send=False):
    protocol = read_json(release / "freeze_manifest.json")["payload"]["protocol"]
    model_id = protocol["models"][0]
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("BPM_", "BEDROCK_", "PYTHON"))}
    env.update(BPM_GENERATION_RELEASE=str(release / "freeze_manifest.json"),
               BPM_SELECTION_RELEASE=str(repo / RELEASE_PATH / "freeze_manifest.json"),
               BPM_ALLOW_EXTERNAL_API="1" if send else "0", AWS_EC2_METADATA_DISABLED="true",
               LLM_PROVIDER="bedrock", BEDROCK_MODEL_ID=model_id,
               AWS_REGION="us-east-2", BEDROCK_MAX_TOKENS="8192")
    return env


_running = lock_in_use


def _run_offline(command, repo, release):
    result = subprocess.run(command, cwd=release / "source", env=_environment(repo, release),
                            capture_output=True, text=True, timeout=180, check=False)
    if result.returncode:
        details = redact_text((result.stderr or result.stdout).strip())
        if "同じreleaseの操作がすでに進行中です。" in details:
            raise RuntimeError("同じreleaseの処理が実行中です。進捗とログを確認し、終了後に操作してください。")
        raise RuntimeError(details)
    return result.stdout


def _launch(command, repo, release, lock, log, *, send=False, pass_lock=False, activity,
            target=None, workers=None):
    if send and os.environ.get("BPM_EVALUATION7_OFFLINE") == "1":
        raise RuntimeError("この起動設定では外部APIを使用できません。")
    lock.parent.mkdir(parents=True, exist_ok=True)
    stop = lock.parent / "stop.request" if send else None
    with exclusive_lock(lock) as descriptor:
        if stop:
            stop.unlink(missing_ok=True)
        if send or pass_lock:
            command = [*command, "--lock-fd", str(descriptor)]
        evaluations, title = activity
        launch_tracked(repo, command, cwd=release / "source", env=_environment(repo, release, send=send),
                       log=log, lock=lock, descriptors=(descriptor,), evaluations=evaluations,
                       title=title, stop=stop, target=target, workers=workers)


def render(repo: Path, settings: dict):
    st.markdown("### 154日・提案手法のパターン生成")
    st.caption("評価5と評価8で共用。評価7で選定したK・hを使用し、5 run × 4時間帯を生成します。")
    model_id = settings["model_id"]
    try:
        _, workspace_relative, namespace = protocol_paths(model_id, settings.get("evaluation"))
    except ValueError:
        st.info("GPT-6.2 SolまたはClaude Opus 5.5を選択してください。")
        return
    manifest, k, h = settings["formal_selection"]
    st.caption(f"K={k}、h={h} · GPT-6.2 Solの正式選定manifest: {manifest}")
    condition = f"aruba_154_{k}_{h}"
    workspace = repo / workspace_relative
    current_runner = repo / "scripts/run_aruba_154_generation.py"
    current_extractor = repo / "src/behavior_pattern_mining/llm/pattern_extractor.py"
    parallel_module = repo / "src/behavior_pattern_mining/llm/parallel_generation.py"
    def generation_compatible(path):
        pairs = (
            (path / "source/scripts/run_aruba_154_generation.py", current_runner),
            (path / "source/src/behavior_pattern_mining/llm/parallel_generation.py", parallel_module),
            (path / "source/src/behavior_pattern_mining/llm/pattern_extractor.py", current_extractor),
        )
        return all(frozen.is_file() and sha256(frozen) == sha256(current) for frozen, current in pairs)

    def saved_complete(path):
        status_path = path / namespace / "results" / condition / "generation_status.json"
        try:
            status = read_json(status_path)
        except (OSError, ValueError):
            return False
        return (status.get("generation_complete") is True and status.get("processing_complete") is True
                and not status.get("failures"))

    choices = sorted((path.parent for path in workspace.glob("*/freeze_manifest.json")
                      if saved_complete(path.parent) or generation_compatible(path.parent)),
                     key=lambda path: (saved_complete(path),
                                       (path / namespace / "inputs" / condition / "input_preparation_154.json").is_file(),
                                       path.stat().st_mtime), reverse=True)
    release = release_picker(choices, "aruba154_id")
    if release is None:
        prepare_action("aruba154_release", lambda: prepare(repo, model_id, settings.get("evaluation")))
        st.caption("次に154日分の入力を検証します。")
        return
    source = release / "source"
    namespace = read_json(release / "freeze_manifest.json")["payload"]["protocol"]["protocol_id"]
    root = release / namespace
    inputs = root / f"inputs/{condition}"
    results = root / f"results/{condition}"
    plans = render_plan_status(release, [("提案手法", results, True)])
    prep_lock = release / "prepare_154.lock"
    gen_lock = results.parent / "generation.lock"
    if not generation_compatible(release):
        from app.aruba_scoring import render_scoring

        st.caption("このreleaseの保存済みパターンを採点できます。")
        render_scoring(repo, release, settings, inputs, results, plans, gen_lock)
        return
    preparing = _running(prep_lock)
    running = _running(gen_lock)
    source_workspaces = {values[1] for scopes in MODEL_PROTOCOLS.values() for values in scopes.values()}
    candidates = [path for candidate_workspace in source_workspaces
                  for path in (repo / candidate_workspace).glob(f"*/{namespace}/inputs/{condition}/input_preparation_154.json")
                  if path.parents[3] != release]
    if not candidates:
        candidates = [path for candidate_workspace in source_workspaces
                      for path in (repo / candidate_workspace).glob(f"*/*/inputs/{condition}/input_preparation_154.json")
                      if path.parents[3] != release]
    if not plans and candidates and not inputs.exists():
        origin = st.selectbox("再利用する検証済み154日入力", candidates,
                              format_func=lambda path: path.parents[3].name, key="aruba154_reuse_source")
        if st.button("154日入力を検証して再利用", disabled=preparing or running, key="aruba154_reuse"):
            origin_release = origin.parents[3]
            reuse_command = [sys.executable, "-I", "-B", str(source / "scripts/reuse_aruba_154_inputs.py"),
                             "--origin-release", str(origin_release / "freeze_manifest.json"),
                             "--origin-inputs", str(origin.parent), "--output-dir", str(inputs)]
            try:
                with exclusive_lock(prep_lock):
                    st.success(_run_offline(reuse_command, repo, release))
                st.rerun()
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                st.error(redact_text(str(exc)))
    input_ready = (inputs / "input_preparation_154.json").is_file()
    if not input_ready and st.button("154日分の前処理を作成", type="primary", disabled=preparing or running or inputs.exists(),
                                     key="aruba154_prepare"):
        command = [sys.executable, "-I", "-B", "-u", str(source / "scripts/prepare_aruba_154_formal.py"),
                   "--source", str(repo / "new_labeled_data/aruba.txt"), "--sensor-map",
                   str(repo / "configs/aruba_sensor_map_individual.json"), "--best-condition-manifest",
                   str(manifest), "--output-dir", str(inputs)]
        try:
            _launch(command, repo, release, prep_lock, release / "prepare_154.log",
                    activity=(("評価5", "評価8"), "154日入力の準備"))
            st.rerun()
        except (OSError, RuntimeError) as exc:
            st.error(redact_text(str(exc)))
    if preparing:
        refresh_at_finish(prep_lock)
        st.info("154日分の前処理を作成中です。「実行管理」で状況を確認できます。")
    if not input_ready and not preparing:
        st.caption("次の操作　154日分の前処理を作成するか、保存済み入力を検証して再利用")
    if inputs.exists() and not preparing and not (inputs / "input_preparation_154.json").is_file():
        st.warning("入力準備が途中で停止しています。既存ファイルを保全し、別のreleaseで準備してください。")
    command = [sys.executable, "-I", "-B", "-u", str(source / "scripts/run_aruba_154_generation.py"),
               "--inputs", str(inputs), "--results", str(results)]
    if input_ready:
        prepare_action("aruba154_contract", lambda: prepare_plan(command, repo, release),
                       ready=bool(plans), busy=preparing or running)
    render_downstream_generation(command, repo, release, gen_lock, release / "generation_154.log",
                                 settings, plans, running, results, "aruba154",
                                 (("評価5", "評価8"), "パターン生成・154日・提案手法"))
    from app.aruba_scoring import render_scoring
    render_scoring(repo, release, settings, inputs, results, plans, gen_lock)
    with st.expander("前処理と検証の詳細"):
        st.code(str(inputs), language="text")
        log = release / "prepare_154.log"
        if log.is_file():
            from app.evaluation7_formal import _tail_log
            st.code(_tail_log(log), language="text")


def prepare_plan(command, repo, release):
    _run_offline(command + ["--stage", "prepare"], repo, release)
    _run_offline(command + ["--stage", "dry-run"], repo, release)


def render_downstream_generation(command, repo, release, lock, log, settings, plans, running,
                                 results, key, activity):
    if not plans:
        return
    from app.downstream_progress import generation_complete

    completed = generation_complete(plans)
    workers = generation_confirmation(release, key, settings, plans, running, results, completed=completed)
    if workers is not None:
        try:
            _run_offline(command + ["--stage", "dry-run"], repo, release)
            _launch(command + ["--stage", "run", "--confirm-release", release.name, "--workers", str(workers)],
                    repo, release, lock, log, send=True, activity=activity,
                    target=results if key != "switchbot" else results.parent, workers=workers)
            st.rerun()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    with st.expander("生成状況と検証ログ"):
        if st.button("オフラインで保存記録を再検証", disabled=running, key=f"{key}_dry"):
            try:
                st.code(_run_offline(command + ["--stage", "dry-run"], repo, release), language="text")
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                st.error(redact_text(str(exc)))
        render_progress(plans, lock, log, key)
    if running:
        st.caption("同じ保存領域で処理が進行中です。中断は「実行管理」から要求できます。")
