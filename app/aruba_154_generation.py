"""Existing dashboard controls for the 154-day generation-only CLI."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import streamlit as st

from app.evaluation7_selection import MANIFEST_PATH, RELEASE_PATH
from app.utils import redact_text
from scripts.prepare_downstream_release import prepare
from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock
from src.behavior_pattern_mining.generation_release import read_json, sha256


def _environment(repo, release, *, send=False):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("BPM_", "BEDROCK_", "PYTHON"))}
    env.update(BPM_GENERATION_RELEASE=str(release / "freeze_manifest.json"),
               BPM_SELECTION_RELEASE=str(repo / RELEASE_PATH / "freeze_manifest.json"),
               BPM_ALLOW_EXTERNAL_API="1" if send else "0", AWS_EC2_METADATA_DISABLED="true",
               LLM_PROVIDER="bedrock", BEDROCK_MODEL_ID="us.openai.gpt-6.2-sol",
               AWS_REGION="us-east-2", BEDROCK_MAX_TOKENS="8192")
    return env


def _running(lock):
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with exclusive_lock(lock):
            return False
    except RuntimeError:
        return True


def _run_offline(command, repo, release):
    result = subprocess.run(command, cwd=release / "source", env=_environment(repo, release),
                            capture_output=True, text=True, timeout=180, check=False)
    if result.returncode:
        details = redact_text((result.stderr or result.stdout).strip())
        if "同じreleaseの操作がすでに進行中です。" in details:
            raise RuntimeError("同じreleaseの処理が実行中です。進捗とログを確認し、終了後に操作してください。")
        raise RuntimeError(details)
    return result.stdout


def _launch(command, repo, release, lock, log, *, send=False, pass_lock=False):
    with exclusive_lock(lock) as descriptor:
        if send:
            (lock.parent / "stop.request").unlink(missing_ok=True)
        if send or pass_lock:
            command += ["--lock-fd", str(descriptor)]
        with log.open("a", encoding="utf-8") as stream:
            subprocess.Popen(command, cwd=release / "source", env=_environment(repo, release, send=send),
                             stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                             pass_fds=(descriptor,), start_new_session=True)


def render(repo: Path, settings: dict):
    st.markdown("### 154日・提案手法のパターン生成")
    st.caption("評価5と評価8で共用。評価7で選定したK・hを使用し、5 run × 4時間帯を生成します。")
    if settings["model_id"] != "us.openai.gpt-6.2-sol":
        st.info("GPT-6.2 Solを選択してください。")
        return
    if st.button("下流生成用releaseを準備", key="aruba154_release"):
        try:
            st.success(f"凍結済みrelease  {prepare(repo).name}")
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    workspace = repo / "artifacts/downstream_gpt62_sol"
    current_runner = repo / "scripts/run_aruba_154_generation.py"
    current_extractor = repo / "src/behavior_pattern_mining/llm/pattern_extractor.py"
    parallel_module = repo / "src/behavior_pattern_mining/llm/parallel_generation.py"
    choices = sorted((path.parent for path in workspace.glob("*/freeze_manifest.json")
                      if (path.parent / "source/scripts/run_aruba_154_generation.py").is_file()
                      and sha256(path.parent / "source/scripts/run_aruba_154_generation.py") == sha256(current_runner)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/parallel_generation.py") == sha256(parallel_module)
                      and sha256(path.parent / "source/src/behavior_pattern_mining/llm/pattern_extractor.py") == sha256(current_extractor)),
                     key=lambda path: ((path / "downstream_gpt62_sol_v1/inputs/aruba_154_15_0/input_preparation_154.json").is_file(),
                                       path.stat().st_mtime), reverse=True)
    if not choices:
        return
    release = st.selectbox("下流生成用release", choices, format_func=lambda path: path.name, key="aruba154_id")
    source = release / "source"
    root = release / "downstream_gpt62_sol_v1"
    inputs = root / "inputs/aruba_154_15_0"
    results = root / "results/aruba_154_15_0"
    prep_lock = release / "prepare_154.lock"
    gen_lock = results.parent / "generation.lock"
    preparing = _running(prep_lock)
    running = _running(gen_lock)
    candidates = [path for path in workspace.glob("*/downstream_gpt62_sol_v1/inputs/aruba_154_15_0/input_preparation_154.json")
                  if path.parents[3] != release]
    if candidates and not inputs.exists():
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
    if st.button("154日入力を準備", disabled=preparing or (inputs / "input_preparation_154.json").exists(),
                 key="aruba154_prepare"):
        command = [sys.executable, "-I", "-B", "-u", str(source / "scripts/prepare_aruba_154_formal.py"),
                   "--source", str(repo / "new_labeled_data/aruba.txt"), "--sensor-map",
                   str(repo / "configs/aruba_sensor_map_individual.json"), "--best-condition-manifest",
                   str(repo / MANIFEST_PATH), "--output-dir", str(inputs)]
        try:
            _launch(command, repo, release, prep_lock, release / "prepare_154.log")
            st.rerun()
        except (OSError, RuntimeError) as exc:
            st.error(redact_text(str(exc)))
    st.write("入力準備中" if preparing else ("154日入力あり" if (inputs / "input_preparation_154.json").is_file() else "154日入力未完了"))
    if inputs.exists() and not preparing and not (inputs / "input_preparation_154.json").is_file():
        st.warning("入力準備が途中で停止しています。既存ファイルを保全し、別のreleaseで準備してください。")
    command = [sys.executable, "-I", "-B", "-u", str(source / "scripts/run_aruba_154_generation.py"),
               "--inputs", str(inputs), "--results", str(results)]
    if st.button("生成契約と20要求を準備", disabled=preparing or running or not (inputs / "input_preparation_154.json").exists(),
                 key="aruba154_contract"):
        try:
            st.success(_run_offline(command + ["--stage", "prepare"], repo, release))
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    if st.button("dry-runで契約を検証", disabled=running, key="aruba154_dry"):
        try:
            st.success(_run_offline(command + ["--stage", "dry-run"], repo, release))
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
    if running and st.button("新規送信を停止", key="aruba154_stop"):
        (results.parent / "stop.request").touch()
        st.info("送信中の要求の保存を待ちます。")
    st.write(f"モデル GPT-6.2 Sol · release {release.name} · Aruba 154日 · 20要求")
    st.write(f"保存先  {results}")
    with st.form("aruba154_start"):
        workers = st.number_input("同時並列実行数", min_value=1, max_value=4, value=1, step=1)
        confirmed = st.checkbox("この生成プロセスでの有料API送信を許可する")
        code = st.text_input(f"release IDの末尾8文字  {release.name[-8:]}")
        submitted = st.form_submit_button("生成のみを開始・再開", disabled=running or settings["dry_run"])
    if submitted:
        if not confirmed or code.strip() != release.name[-8:] or os.environ.get("BPM_EVALUATION7_OFFLINE") == "1":
            st.error("有料送信の許可とrelease IDの確認が必要です。")
        else:
            try:
                _run_offline(command + ["--stage", "dry-run"], repo, release)
                _launch(command + ["--stage", "run", "--confirm-release", release.name, "--workers", str(workers)], repo, release,
                        gen_lock, release / "generation_154.log", send=True)
                st.rerun()
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                st.error(redact_text(str(exc)))
    plan_path = results / "generation_plan.json"
    if plan_path.is_file():
        try:
            rows = []
            for cell in read_json(plan_path)["cells"]:
                group = f"run{cell['run']}_state_transition_{cell['time_band']}"
                requests = results / "requests"
                responses = [read_json(path) for path in sorted(requests.glob(f"{group}_attempt*_response.json"))]
                status = "未実行"
                if responses:
                    last = responses[-1]
                    if last.get("failure_class"):
                        status = "失敗"
                    elif last.get("status") == "response_received":
                        status = "正常"
                    else:
                        status = last.get("status", "不明")
                if (requests / f"{group}.pending").exists():
                    status = "送信中" if running else "pending"
                rows.append({"run": cell["run"], "時間帯": cell["time_band"], "状態": status, "試行": len(responses)})
            st.dataframe(rows, hide_index=True, width="stretch")
        except (OSError, ValueError, KeyError) as exc:
            st.error(redact_text(str(exc)))
    for name in ("prepare_154.log", "generation_154.log"):
        path = release / name
        if path.is_file():
            with st.expander(name):
                st.code(redact_text("\n".join(path.read_text(encoding="utf-8").splitlines()[-60:])))
