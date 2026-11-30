"""Read durable dashboard and formal generation activity in one place."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
import fcntl
from pathlib import Path

import streamlit as st

from app.batch_runner import cancellation_request_path, discover_batch_statuses, read_json, request_batch_cancellation
from app.command_builder import display_path
from app.utils import load_history, redact_text
from scripts.prepare_downstream_release import MODEL_PROTOCOLS as DOWNSTREAM_MODEL_PROTOCOLS
from src.behavior_pattern_mining.evaluation.evaluation7_monitor import Rates, ledger_progress


_MODEL = "GPT-6.2 Sol"
_STATES = {
    "queued": "待機中",
    "running": "実行中",
    "succeeded": "正常完了",
    "failed": "失敗",
    "blocked_missing_inputs": "入力待ち",
    "cancelled": "中断済み",
}
LIVE_STATES = {"待機中", "実行中", "中断処理中", "準備中"}


@dataclass
class Activity:
    evaluations: tuple[str, ...]
    title: str
    state: str
    path: Path
    model: str = _MODEL
    progress: tuple[int, int] | None = None
    unit: str = "件"
    started: str | None = None
    finished: str | None = None
    updated: str | None = None
    detail: str | None = None
    log: Path | None = None
    stop: Path | None = None
    is_batch: bool = False
    details: dict = field(default_factory=dict)


def lock_in_use(path: Path) -> bool:
    """Observe a worker lock without creating it or altering existing artifacts."""
    try:
        with path.open("rb") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
    except FileNotFoundError:
        return False
    return False


def modified(path):
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
    except OSError:
        return None


def generation_state(*, active, stopping, complete, success, failures, pending, total, recorded, interrupted=False):
    if active:
        return "中断処理中" if stopping else "実行中"
    if pending:
        return "配送状態不明・要確認"
    if complete and total and success == total and not failures:
        return "正常完了"
    if failures:
        return "一部失敗" if success else "失敗"
    if interrupted:
        return "中断済み"
    return "要確認" if recorded else "実行可能"


def generation_summary(rows, statuses, *, active, stopping=False, interrupted=False):
    counts = Counter(row["状態"] for row in rows)
    success = counts["正常"] + counts["空結果"]
    failures = counts["失敗"]
    pending = sum(row.get("pending", row["状態"] == "pending") for row in rows)
    needs_review = counts["要確認"]
    details = {
        "正常（空結果を除く）": counts["正常"],
        "空結果": counts["空結果"],
        "失敗": failures,
        "pending": pending,
        "記録の要確認": needs_review,
        "送信試行の記録": sum(row.get("attempts", row.get("試行", 0)) for row in rows),
    }
    for field, label in (("input_tokens", "入力 tokens"), ("output_tokens", "出力 tokens"),
                         ("missing_usage", "usage欠損の試行"), ("usd", "記録済みusageの概算 USD")):
        if rows and all(field in row for row in rows):
            details[label] = round(sum(row[field] for row in rows), 4)
    if "入力 tokens" in details and "出力 tokens" in details:
        details["合計 tokens"] = details["入力 tokens"] + details["出力 tokens"]
    if rows and all("timed_responses" in row for row in rows):
        timed = sum(row["timed_responses"] for row in rows)
        seconds = sum(row["response_seconds"] for row in rows)
        details["応答時間の記録件数"] = timed
        if timed:
            details["API応答時間の合計（秒）"] = round(seconds, 2)
            details["平均API応答時間（秒）"] = round(seconds / timed, 2)
    complete = bool(statuses) and all(
        status.get("processing_complete") is True and status.get("generation_complete") is True
        and not status.get("failures") for status in statuses
    )
    state = generation_state(active=active, stopping=stopping, complete=complete, success=success,
                             failures=failures, pending=pending, total=len(rows),
                             recorded=any(statuses) or details["送信試行の記録"] > 0,
                             interrupted=interrupted)
    if not active and not pending and needs_review and state != "一部失敗":
        state = "要確認"
    return state, (success + failures, len(rows)), details


@st.cache_data(ttl=4, show_spinner=False)
def _evaluation7_activity(directory: Path, active: bool):
    from src.behavior_pattern_mining.evaluation.evaluation7_formal import data_root

    path = directory / "batch_status.json"
    status = read_json(path) or {}
    release = read_json(directory / "freeze_manifest.json")
    log = directory / "generation.log"
    stop = directory / "stop.request"
    model_id = release.get("payload", {}).get("protocol", {}).get("models", ["取得不可"])[0] if release else "取得不可"
    model_label = {"us.openai.gpt-6.2-sol": "GPT-6.2 Sol",
                   "us.anthropic.claude-opus-5-5": "Claude Opus 5.5"}.get(model_id, model_id)
    job = Activity(("評価7",), "パターン生成", "要確認", path, model=model_label, updated=modified(path),
                   log=log, stop=stop if active else None)
    try:
        if release is None or release["sha256"] != directory.name:
            raise ValueError("凍結済みの実験条件を確認できません。")
        plan = read_json(data_root(directory, release) / "generation_plan.json")
        if not plan or plan["release"] != directory.name:
            raise ValueError("要求一覧を確認できません。")
        rates_record = read_json(directory / "rates.json") or {}
        rates = Rates(**rates_record.get("rates", {}))
        rows = ledger_progress(directory, release, plan, rates, running=active)
        job.state, job.progress, job.details = generation_summary(
            rows, [status], active=active, stopping=stop.is_file(),
            interrupted=status.get("state") in {"cancelled", "budget"},
        )
        paths = (data_root(directory, release) / "results").glob("*/requests/*_response.json")
        durations = []
        for path in paths:
            response = read_json(path) or {}
            duration = response.get("duration_sec")
            if (response.get("formal_release_sha256") == directory.name
                    and isinstance(duration, (float, int)) and duration >= 0):
                durations.append(duration)
        job.details["応答時間の記録件数"] = len(durations)
        if durations:
            job.details["API応答時間の合計（秒）"] = round(sum(durations), 2)
            job.details["平均API応答時間（秒）"] = round(sum(durations) / len(durations), 2)
        job.details["並列数の設定"] = status.get("workers", "取得不可")
        job.details["処理中の条件（K・h）"] = status.get("active_conditions", "取得不可") if active else []
        job.detail = status.get("error")
        if status.get("state") == "failed" and job.state == "要確認":
            job.state = "失敗"
        if status and not rates_record:
            job.details.pop("記録済みusageの概算 USD", None)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        job.detail = redact_text(str(exc))
        if active:
            job.state = "中断処理中" if stop.is_file() else "実行中"
    return job


def _downstream_target(root):
    name = root.name
    if name.startswith("aruba_154_"):
        return ("評価5", "評価8"), "154日・提案手法", [(root, True)]
    if name.startswith("aruba_14_direct_"):
        return ("評価6",), "14日・Full LLM単独", [(root, False)]
    if name.startswith("aruba_14_strict_"):
        return ("評価6",), "14日・Strict", [(root / "proposed", False), (root / "llm_only", False)]
    if name.startswith("switchbot_"):
        return ("評価10",), "SwitchBot", [(root / "patterns", True)]
    return (), "", []


@st.cache_data(ttl=4, show_spinner=False)
def _downstream_activity(root: Path, active: bool):
    from app.downstream_progress import request_rows

    release = root.parents[2]
    evaluations, title, targets = _downstream_target(root)
    protocol = read_json(release / "freeze_manifest.json")["payload"]["protocol"]
    model_id = protocol["models"][0]
    model_label = {"us.openai.gpt-6.2-sol": "GPT-6.2 Sol",
                   "us.anthropic.claude-opus-5-5": "Claude Opus 5.5"}.get(model_id, model_id)
    plans = []
    statuses = []
    updated = []
    for directory, mode_names in targets:
        path = directory / "generation_plan.json"
        plan = read_json(path)
        if not plan or plan.get("release") != release.name:
            return None
        plans.append((directory.name, directory, mode_names, plan["cells"]))
        status_path = directory / "generation_status.json"
        statuses.append(read_json(status_path) or {})
        updated.extend(value for value in (modified(status_path), modified(path)) if value)

    stop = root.parent / "stop.request"
    job = Activity(evaluations, f"パターン生成・{title}", "要確認", root, model=model_label,
                   updated=max(updated, default=None))
    try:
        rows = request_rows(plans, active)
        job.state, job.progress, job.details = generation_summary(
            rows, statuses, active=active, stopping=stop.is_file(),
            interrupted=False,
        )
        if active:
            job.stop = stop
            job.details["処理中（手法・run・時間帯）"] = [
                f"{row['手法']} / {row['run']} / {row['時間帯']}"
                for row in rows if row["状態"] == "処理中・未確定"
            ]
    except (OSError, KeyError, TypeError, ValueError) as exc:
        job.detail = redact_text(str(exc))
    return job


def discover_activity(repo):
    jobs = []
    for path, status in discover_batch_statuses(repo / "output"):
        state = _STATES.get(status.get("status"), "要確認")
        if state == "正常完了" and status.get("dry_run"):
            state = "プレビュー記録済み"
        if status.get("status") in {"queued", "running"} and cancellation_request_path(path).exists():
            state = "中断処理中"
        failure = next((step for step in status.get("steps", []) if step["status"] in
                        {"failed", "blocked_missing_inputs"}), {})
        logs = failure.get("log_path") or status.get("current_log_path")
        title = "一括実行"
        if status.get("total_steps") == 1 and status.get("steps"):
            title = status["steps"][0].get("title", title)
        jobs.append(Activity((status["evaluation"],), title, state, path,
                             model=status["model_label"], unit="工程",
                             progress=(status.get("completed_steps", 0), status.get("total_steps", 0)),
                             started=status.get("started_at"), finished=status.get("finished_at"),
                             updated=status.get("updated_at"), is_batch=True,
                             detail=failure.get("error") or status.get("error") or status.get("current_step_title"),
                             log=Path(logs) if logs else None))
    for history in (repo / "output").glob("*/logs/evaluation_dashboard/command_history.jsonl"):
        for record in load_history(history.parent):
            if not isinstance(record, dict) or record.get("batch") or not record.get("log_path"):
                continue
            log = repo / record["log_path"]
            state = "プレビュー記録済み" if record.get("dry_run") and log.is_file() else "要確認"
            jobs.append(Activity((record.get("evaluation", "評価"),), record.get("title", "個別工程"),
                                 state, log, model=record.get("model_label", "取得不可"),
                                 updated=modified(log), log=log))
    latest_by_target = {}
    tracked_locks = set()
    for path in sorted((repo / "output/dashboard_activity").glob("*.json"),
                       key=lambda path: path.stat().st_mtime_ns, reverse=True):
        record = read_json(path)
        if not record or not all(record.get(key) for key in ("evaluations", "title", "lock", "status")):
            continue
        lock = Path(record["lock"])
        active = record["status"] == "running" and lock_in_use(lock)
        if active:
            tracked_locks.add(lock)
        target = Path(record["target"]) if record.get("target") else None
        stop = Path(record["stop"]) if record.get("stop") else None
        state = _STATES.get(record["status"], "要確認")
        if record["status"] == "running" and not active:
            state = "要確認"
        elif target and state == "正常完了":
            state = "要確認"
        elif active and stop and stop.is_file():
            state = "中断処理中"
        job = Activity(tuple(record["evaluations"]), record["title"], state, path,
                       started=record.get("started_at"), finished=record.get("finished_at"),
                       updated=record.get("finished_at") or record.get("started_at"),
                       log=Path(record["log"]) if record.get("log") else None,
                       stop=stop if active else None)
        if record.get("workers") is not None:
            job.details["並列数の設定"] = record["workers"]
        if target and target not in latest_by_target:
            latest_by_target[target] = job
        jobs.append(job)

    def merge_generation(summary, target):
        tracked = latest_by_target.get(target)
        if tracked is None:
            jobs.append(summary)
            return
        if summary.state != "実行可能" and (
            tracked.state not in {"失敗", "中断済み"} or summary.state in {"一部失敗", "配送状態不明・要確認"}
        ):
            tracked.state = summary.state
        tracked.progress = summary.progress
        tracked.detail = summary.detail
        tracked.details = {**tracked.details, **summary.details}
        tracked.updated = max(filter(None, (tracked.updated, summary.updated)), default=None)

    # evaluation7_monitor also imports evaluation7_formal. Keep this import
    # local so Streamlit module loading cannot observe it half initialized.
    from src.behavior_pattern_mining.evaluation.evaluation7_formal import MODEL_PROTOCOLS as evaluation7_protocols

    for model_id, scopes in evaluation7_protocols.items():
        workspace_name = scopes[2]
        for ready in (repo / workspace_name).glob("*/ready.json"):
            directory = ready.parent
            merge_generation(_evaluation7_activity(directory, lock_in_use(directory / "run.lock")), directory)
            scoring_log = directory / "scoring.log"
            if model_id == "us.openai.gpt-6.2-sol" and scoring_log.is_file() and not any(job.log == scoring_log for job in jobs):
                completion = next((directory / "source/results").glob(
                    "gpt-6.2-sol/*/7_param_search_14d_5runs_individual_holdout/evaluation7_completion.json"), None)
                state = "実行中" if lock_in_use(directory / "scoring.lock") else "正常完了" if completion else "要確認"
                jobs.append(Activity(("評価7",), "採点とK・h選定", state, scoring_log, log=scoring_log,
                                     updated=modified(completion or scoring_log)))
    downstream_workspaces = {
        (model_id, scope, values[1])
        for model_id, scopes in DOWNSTREAM_MODEL_PROTOCOLS.items()
        for scope, values in scopes.items()
    }
    for model_id, scope, workspace_name in sorted(downstream_workspaces, key=lambda row: (row[0], row[1])):
        for release in (repo / workspace_name).glob("*/freeze_manifest.json"):
            protocol = read_json(release)["payload"]["protocol"]
            namespace = protocol["protocol_id"]
            base = release.parent / namespace / "results"
            for root in base.glob("*"):
                if not root.is_dir() or not _downstream_target(root)[0]:
                    continue
                try:
                    switchbot = root.name.startswith("switchbot_")
                    lock = root / "generation.lock" if switchbot else base / "generation.lock"
                    tracked = latest_by_target.get(root)
                    active = bool(tracked and tracked.state in LIVE_STATES)
                    if switchbot and lock not in tracked_locks:
                        active = lock_in_use(lock)
                    job = _downstream_activity(root, active)
                except (OSError, KeyError, TypeError, ValueError):
                    job = Activity(_downstream_target(root)[0], "パターン生成", "要確認", root)
                if job:
                    merge_generation(job, root)
                if active and not job:
                    jobs.append(Activity(("評価10",), "入力の検証", "準備中", root))
                if root / "evaluation.lock" not in tracked_locks and lock_in_use(root / "evaluation.lock"):
                    jobs.append(Activity(("評価10",), "採点", "実行中", root / "evaluation.lock"))
            if base / "generation.lock" not in tracked_locks and lock_in_use(base / "generation.lock"):
                jobs.append(Activity(("評価5", "評価6", "評価8"), "Arubaの下流処理", "実行中", base / "generation.lock",
                                     detail="既存の共有ロックで稼働を検知。実行中の手法を特定できる記録がありません。"))
            prep_log = release.parent / "prepare_154.log"
            if prep_log.is_file() and not any(job.log == prep_log for job in jobs):
                ready = any((release.parent / namespace / "inputs").glob("aruba_154_*/input_preparation_154.json"))
                state = "準備中" if lock_in_use(release.parent / "prepare_154.lock") else "準備完了" if ready else "要確認"
                evaluations = (scope,) if scope != "default" else ("評価5", "評価6", "評価8", "評価10")
                jobs.append(Activity(evaluations, "154日入力の準備", state, prep_log,
                                     model={"us.openai.gpt-6.2-sol": "GPT-6.2 Sol",
                                            "us.anthropic.claude-opus-5-5": "Claude Opus 5.5"}.get(model_id, model_id),
                                     updated=modified(prep_log), log=prep_log))
    return sorted(jobs, key=lambda job: job.updated or "", reverse=True)


def _render_job(job):
    with st.container(border=True):
        st.markdown(f"**{'・'.join(job.evaluations)}　{job.title}**")
        st.caption(f"{job.model} · {job.state}")
        if job.progress and job.progress[1] > 0:
            done, total = job.progress
            st.progress(min(max(done / total, 0), 1), text=f"{done} / {total} {job.unit}　{done / total:.0%}")
        if job.detail:
            st.text(redact_text(job.detail))
        counters = {key: job.details[key] for key in ("正常（空結果を除く）", "空結果", "失敗", "pending")
                    if key in job.details}
        if counters:
            st.caption(" · ".join(f"{label} {value}" for label, value in counters.items()))
        if job.state in LIVE_STATES and (job.is_batch or job.stop):
            if st.button("中断を要求", key=f"activity_stop_{job.path}", disabled=job.state == "中断処理中"):
                if job.is_batch:
                    ok, message = request_batch_cancellation(job.path)
                    (st.success if ok else st.warning)(message)
                else:
                    job.stop.touch()
                    st.info("送信を停止し、応答の保存を待ちます。再開は評価画面で行えます。")
        with st.expander("時刻・使用量・ログ"):
            elapsed = "取得不可"
            if job.started:
                try:
                    end = datetime.fromisoformat(job.finished) if job.finished else (
                        datetime.now(timezone.utc) if job.state in LIVE_STATES else None
                    )
                    if end:
                        elapsed = f"{(end - datetime.fromisoformat(job.started)).total_seconds():,.0f} 秒"
                except ValueError:
                    pass
            for label, value in {
                "開始": job.started, "終了": job.finished, "最終更新": job.updated, "経過時間": elapsed,
                "推定残り時間・完了時刻・残り費用": "算出に必要な記録なし",
                **{label: job.details.get(label) for label in (
                    "入力 tokens", "出力 tokens", "合計 tokens", "送信試行の記録", "usage欠損の試行",
                    "API応答時間の合計（秒）", "平均API応答時間（秒）", "記録済みusageの概算 USD",
                    "並列数の設定",
                )},
                **{key: value for key, value in job.details.items() if key not in counters},
            }.items():
                st.caption(f"{label}　{value if value is not None else '取得不可'}")
            st.code(display_path(job.path), language="text")
            if job.log and job.log.is_file():
                with job.log.open("rb") as stream:
                    stream.seek(max(0, job.log.stat().st_size - 8000))
                    st.code(redact_text(stream.read().decode("utf-8", errors="replace")), language="text")


@st.fragment(run_every=4)
def render_activity(repo):
    jobs = discover_activity(repo)
    active = [job for job in jobs if job.state in LIVE_STATES]
    st.header("実行管理")
    st.caption(f"実行・待機中 {len(active)} 件 · 4秒ごとに更新")
    if not jobs:
        st.info("記録された実行はありません。「評価」から実験の準備を始められます。")
        return
    scope = st.selectbox("表示する評価", ["すべて", *(f"評価{n}" for n in range(4, 11))])
    if scope != "すべて":
        jobs = [job for job in jobs if scope in job.evaluations]
    st.subheader("進行中")
    active = [job for job in jobs if job.state in LIVE_STATES]
    if not active:
        st.caption("進行中の実行はありません。")
    for job in active:
        _render_job(job)
    st.subheader("実行履歴と準備状況")
    finished = [job for job in jobs if job.state not in LIVE_STATES]
    if finished:
        limit = st.selectbox("表示件数", [10, 25, 50, "すべて"])
        for job in finished if limit == "すべて" else finished[:limit]:
            _render_job(job)
    else:
        st.caption("該当する記録はありません。")
