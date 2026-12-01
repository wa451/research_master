"""Dashboard controls for the frozen Hestia generation-only batch."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess

import streamlit as st

from app.activity_worker import launch_tracked
from app.evaluation7_selection import RELEASE_ID, verified_selection
from app.formal_controls import api_disabled
from app.run_activity import lock_in_use
from app.utils import redact_text
from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock
from src.behavior_pattern_mining.generation_release import read_json, sha256
from src.behavior_pattern_mining.llm.result_paths import result_name_for_model

MODELS = ("us.openai.gpt-6.2-sol", "us.anthropic.claude-opus-5-5")
DAYS = (3, 7, 14, 28)
WORKSPACE = Path("artifacts/hestia_parallel_generation")


def paths(release: Path):
    namespace = "hestia_k15_h0_20261130"
    return release / namespace / "inputs", release / namespace / "results"


def releases(repo: Path):
    found = []
    for manifest in (repo / WORKSPACE).glob("*/freeze_manifest.json"):
        directory = manifest.parent
        try:
            record = read_json(manifest)
            ready = read_json(directory / "ready.json")
            inputs, results = paths(directory)
            report = read_json(results / "contract_preparation.json")
            protocol = record["payload"]["protocol"]
            code_paths = ('scripts/run_hestia_generation.py',
                          'Hestia/src/smart_home_sim/experiments/h1_source.py',
                          'Hestia/src/smart_home_sim/experiments/plan.py',
                          'Hestia/src/smart_home_sim/experiments/research.py',
                          'Hestia/src/smart_home_sim/experiments/research_worker.py',
                          'src/behavior_pattern_mining/generation_release.py',
                          'src/behavior_pattern_mining/llm/client.py',
                          'src/behavior_pattern_mining/llm/formal_generation.py',
                          'src/behavior_pattern_mining/llm/pattern_extractor.py',
                          'src/behavior_pattern_mining/llm/provenance.py')
            if (directory.name == record["sha256"] == ready["release"] == report["release"]
                    and report["contracts"] == 144 and report["requests"] == 2880
                    and tuple(protocol["models"]) == MODELS and tuple(protocol["hestia"]["train_days"]) == DAYS
                    and (protocol["hestia"]["n_states"], protocol["hestia"]["hamming_threshold"]) == (15, 0)
                    and all(sha256(repo / name) == sha256(directory / 'source' / name) for name in code_paths)
                    and (inputs / "preparation_status.json").is_file()
                    and (directory / "source/.venv/bin/python").is_file()):
                found.append(directory)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(found, reverse=True)


def environment(release: Path, *, model=None, send=False):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("BPM_", "BEDROCK_", "PYTHON"))}
    source = release / "source"
    env.update(BPM_GENERATION_RELEASE=str(release / "freeze_manifest.json"),
               PYTHONPATH=f"{source}:{source / 'Hestia/src'}", PYTHONDONTWRITEBYTECODE="1",
               LLM_PROVIDER="bedrock", AWS_REGION="us-east-2", AWS_EC2_METADATA_DISABLED="true")
    if model:
        env["BEDROCK_MODEL_ID"] = model
    if send:
        env["BPM_ALLOW_EXTERNAL_API"] = "1"
    return env


def command(release: Path, stage: str, models=(), days=(), workers=1):
    source = release / "source"
    inputs, results = paths(release)
    cmd = [str(source / ".venv/bin/python"), str(source / "scripts/run_hestia_generation.py"),
           "--stage", stage, "--inputs", str(inputs), "--results", str(results)]
    if stage == "extract":
        if (not models or len(set(models)) != len(models) or not set(models).issubset(MODELS)
                or not days or len(set(days)) != len(days) or not set(days).issubset(DAYS)
                or not 1 <= workers <= 16):
            raise ValueError("対象モデルまたは期間が不正です。")
        cmd += ["--allow-api", "--workers", str(workers), "--train-days", *(str(day) for day in days)]
        cmd += ["--all-models"] if len(models) == 2 else ["--model-id", models[0]]
    return cmd


def check_selection(repo: Path, release: Path):
    manifest, k, h = verified_selection(repo)
    policy = read_json(release / 'freeze_manifest.json')['payload']['protocol']['hestia']
    if (k, h) != (policy['n_states'], policy['hamming_threshold']) or sha256(manifest) != policy['selection_manifest_sha256'] or policy['selection_release_sha256'] != RELEASE_ID:
        raise ValueError('評価7の選定条件またはmanifestがreleaseと一致しません。')


def verify(release: Path):
    check_selection(Path(__file__).resolve().parents[1], release)
    result = subprocess.run(command(release, "verify"), cwd=release / "source",
                            env=environment(release), capture_output=True, text=True, timeout=300)
    if result.returncode:
        raise RuntimeError(redact_text(result.stderr or result.stdout))
    return result.stdout


def launch(repo: Path, release: Path, models, days, workers):
    if os.environ.get("BPM_EVALUATION7_OFFLINE") == "1":
        raise RuntimeError("この起動設定では外部APIを使用できません。")
    check_selection(repo, release)
    inputs, results = paths(release)
    del inputs
    lock = results / ".generation.lock"
    with exclusive_lock(lock) as descriptor:
        (results / ".generation.stop").unlink(missing_ok=True)
        cmd = command(release, "extract", models, days, workers) + ["--lock-fd", str(descriptor)]
        launch_tracked(repo, cmd, cwd=release / "source",
                       env=environment(release, model=models[0] if len(models) == 1 else None, send=True),
                       log=release / "generation.log", lock=lock, descriptors=(descriptor,),
                       evaluations=("評価9",), title="Hestiaパターン生成", target=results,
                       workers=workers, stop=results / ".generation.stop")


def progress(results: Path, models, days):
    counts = {"success": 0, "failed": 0, "pending": 0, "attempts": 0, "transport_errors": 0}
    for model in models:
        root = results / result_name_for_model(model) / "windows"
        for day in days:
            directory = root / f"train_{day}d"
            counts["pending"] += sum(1 for _ in directory.rglob("*.pending"))
            counts["attempts"] += sum(1 for p in directory.rglob("*.json")
                                      if p.parent.name == 'requests' and re.search(r'_attempt\d+\.json$', p.name))
            for path in directory.rglob("*_response.json"):
                try:
                    row = read_json(path)
                    if row.get("status") == "response_received":
                        key = "success" if row.get("format_processing", {}).get("status") == "accepted" else "failed"
                        counts[key] += 1
                    else:
                        counts["transport_errors"] += 1
                except (OSError, ValueError, TypeError):
                    continue
    return counts


@st.fragment(run_every=4)
def render_progress(release, models, days):
    _, results = paths(release)
    counts = progress(results, models, days)
    total = len(models) * len(days) * 18 * 5 * 4
    st.progress(min(1.0, (counts['success'] + counts['failed']) / total))
    st.caption(f"対象 {total}要求 · 正常 {counts['success']} · 形式失敗 {counts['failed']} · pending {counts['pending']} · 送信試行 {counts['attempts']}")
    if counts['transport_errors']:
        st.caption(f"送信エラーの試行記録: {counts['transport_errors']}件")
    try:
        status = read_json(results / "generation_batch_status.json")
    except (OSError, ValueError):
        status = None
    running = lock_in_use(results / ".generation.lock")
    state_key = f"hestia_running_{release.name}"
    previous_running = st.session_state.get(state_key, False)
    st.session_state[state_key] = running
    if previous_running and not running:
        st.rerun()
    if running:
        st.info("生成処理中です。ブラウザを閉じても処理は継続します。")
        if status and status.get('state') == 'running':
            st.caption(f"実行中の並列数: {status.get('workers', '不明')}")
        if st.button("中断を要求", key="hestia_stop"):
            (results / ".generation.stop").touch()
            st.rerun()
    elif status:
        st.caption(f"直近バッチ: {status.get('state', '不明')}")
    if counts['pending'] and not running:
        st.warning("配送状態が未確定の要求があります。記録を確認するまで再送できません。")


@st.fragment(run_every=4)
def render_scoring(repo: Path, release: Path, settings: dict):
    from scripts.run_saved_pattern_scoring import command as offline_command

    st.markdown("#### 評価・採点のみ")
    model = settings["model_id"]
    if model not in MODELS:
        st.info("SolまたはOpusを選択してください。")
        return
    inputs, results = paths(release)
    namespace = result_name_for_model(model)
    generated = results / namespace
    markers = list(generated.glob("windows/*/runs/*/*/predictions/llm/complete_*.json"))
    ready = len(markers) == 360
    shared = repo / "results/offline_baselines/evaluation9" / release.name
    frequency_root = shared if shared.is_dir() else inputs
    saved_frequency = sum(
        marker.with_name("frequency.json").is_file()
        for marker in frequency_root.glob("windows/*/runs/*/*/predictions/frequency_completion.json")
    )
    include_frequency = st.checkbox("保存済みfrequencyも採点", disabled=saved_frequency != 72)
    method = "both" if include_frequency and saved_frequency == 72 else "llm"
    st.caption(f"保存済みfrequencyの完了記録 {saved_frequency}/72")
    st.code(str(frequency_root), language="text")
    output_name = "both_verified" if method == "both" and frequency_root == shared else method
    destination = repo / "results" / namespace / "evaluation9_offline" / release.name / output_name
    lock = repo / "output/dashboard_activity/locks" / f"{release.name}_{namespace}_eval9_scoring.lock"
    log = lock.with_suffix(".log")
    active = lock_in_use(lock)
    st.caption(f"{model} · 3/7/14/28日 · LLMの保存済みrun {len(markers)}/360")
    st.code(str(destination), language="text")
    if active:
        st.info("採点中です。")
    elif (destination / "offline_scoring_receipt.json").is_file():
        st.success("選択した手法の採点結果を保存済みです。")
        st.session_state["results_評価9"] = [destination]
    elif destination.exists():
        st.warning("途中の出力があります。採点ログを確認してください。")
    elif not ready:
        st.info("採点保留。完了記録が予定の360 runと一致していません。")
        counts = progress(results, (model,), DAYS)
        st.caption(f"予定1,440要求 · 台帳の正常応答 {counts['success']}・形式失敗 {counts['failed']}"
                   f"・pending {counts['pending']}")
    if st.button("評価・採点のみを実行", key="hestia_score",
                 disabled=not ready or active or destination.exists() or settings["dry_run"]
                 or lock_in_use(results / ".generation.lock")):
        try:
            lock.parent.mkdir(parents=True, exist_ok=True)
            python = str(release / "source/.venv/bin/python")
            arguments = ["--model-id", model, "--method", method]
            if method == "both":
                arguments += ["--frequency-root", str(frequency_root)]
            argv = offline_command(python, repo, "9", release, destination, arguments)
            with exclusive_lock(lock) as fd:
                launch_tracked(repo, argv, cwd=repo, env=environment(release, model=model),
                               log=log, lock=lock, descriptors=(fd,), evaluations=("評価9",),
                               title="採点", target=destination)
            st.rerun(scope="fragment")
        except (OSError, ValueError, RuntimeError) as exc:
            st.error(redact_text(str(exc)))
    if log.is_file():
        with st.expander("採点ログ"):
            st.code(redact_text(log.read_text(encoding="utf-8")[-12000:]), language="text")


def render(repo: Path, settings: dict):
    st.subheader("Hestia 正式パターン生成")
    st.caption("評価7で選定した K=15・h=0 の前処理・生成契約を使用します。採点やK・h選定は行いません。")
    model = settings["model_id"]
    if model in MODELS:
        model_namespace = result_name_for_model(model)
        saved = [path.parent for path in (repo / WORKSPACE).glob("*/freeze_manifest.json")
                 if (paths(path.parent)[0] / "preparation_status.json").is_file()
                 and (path.parent / "source/.venv/bin/python").is_file()]
        saved.sort(key=lambda release: len(list(
            (paths(release)[1] / model_namespace).glob("windows/*/runs/*/*/predictions/llm/complete_*.json")
        )), reverse=True)
        if saved:
            scoring_release = st.selectbox("保存済みHestiaパターンのrelease", saved,
                                           format_func=lambda path: path.name, key="hestia_scoring_release")
            render_scoring(repo, scoring_release, settings)
    candidates = releases(repo)
    if not candidates:
        st.warning("現行の生成画面に対応するHestia releaseがありません。")
        return
    release = st.selectbox("正式release", candidates, format_func=lambda p: p.name, key="hestia_release")
    _, results = paths(release)
    try:
        status = read_json(results / "generation_batch_status.json")
    except (OSError, ValueError):
        status = {}
    default_models = status.get('models', list(MODELS))
    default_days = status.get('days', list(DAYS))
    default_workers = status.get('workers', 1)
    if not default_models or not set(default_models).issubset(MODELS):
        default_models = list(MODELS)
    if not default_days or not set(default_days).issubset(DAYS):
        default_days = list(DAYS)
    if not isinstance(default_workers, int) or not 1 <= default_workers <= 16:
        default_workers = 1
    selection = st.multiselect("生成モデル", MODELS, default=default_models, key="hestia_models")
    days = st.multiselect("学習期間（日）", DAYS, default=default_days, key="hestia_days")
    workers = st.number_input("同時並列数", min_value=1, max_value=16, value=default_workers, step=1, key="hestia_workers")
    if not selection or not days:
        st.info("モデルと学習期間を選択してください。")
        return
    total = len(selection) * len(days) * 18 * 5 * 4
    st.caption(f"release {release.name} · {len(selection)}モデル · {total}要求（保存済み要求を含む）")
    if st.button("releaseと全契約を検証（dry-run）", key="hestia_verify"):
        try:
            with st.spinner("入力と契約をオフラインで検証中"):
                st.success(verify(release))
            st.session_state['hestia_verified'] = release.name
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
            st.session_state.pop('hestia_verified', None)
    render_progress(release, tuple(selection), tuple(days))
    _, results = paths(release)
    disabled = api_disabled(settings) or lock_in_use(results / ".generation.lock")
    with st.form("hestia_start"):
        st.write(f"開始対象: {', '.join(selection)} / {', '.join(map(str, days))}日 / {total}要求 / 並列 {workers}")
        confirmed = st.checkbox("release・モデル・要求数を確認し、外部APIによる生成を許可します", disabled=disabled)
        code = st.text_input(f"release確認コード（末尾8文字: {release.name[-8:]}）", disabled=disabled)
        submit = st.form_submit_button("パターン生成を開始・再開", type="primary", disabled=disabled)
    if submit:
        if not confirmed or code.strip() != release.name[-8:] or st.session_state.get('hestia_verified') != release.name:
            st.error("先に契約を検証し、確認欄とrelease確認コードを入力してください。")
            return
        try:
            launch(repo, release, selection, days, workers)
            st.session_state.pop('hestia_verified', None)
            st.rerun()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            st.error(redact_text(str(exc)))
