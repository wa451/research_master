"""Read downstream generation plans and durable request progress for the dashboard."""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from app.run_activity import generation_summary, lock_in_use
from app.utils import redact_text
from src.behavior_pattern_mining.evaluation.evaluation7_monitor import Rates
from src.behavior_pattern_mining.generation_release import check_release, digest, read_json, sha256


def verified_release(release: Path):
    frozen = check_release(release / "freeze_manifest.json", release / "source")
    if frozen.get("sha256") != release.name or frozen["sha256"] != digest(frozen["payload"]):
        raise ValueError("releaseの固定記録が一致しません。")
    return frozen


def check_plans(release: Path, methods, frozen=None):
    """Check the frozen release identifier, contracts and request grids without sending requests."""
    frozen = frozen or verified_release(release)
    protocol = frozen["payload"]["protocol"]
    expected = {(run, band) for run in protocol["run_ids"] for band in protocol["time_bands"]}
    plans = []
    for label, directory, mode_names in methods:
        contract = read_json(directory / "generation_contract.json")
        payload = contract["payload"]
        plan = read_json(directory / "generation_plan.json")
        cells = plan["cells"]
        if (contract.get("sha256") != digest(payload) or payload.get("formal_release_sha256") != frozen["sha256"]
                or plan.get("release") != frozen["sha256"] or plan.get("contract") != contract["sha256"]
                or len(cells) != len(expected) or {(c["run"], c["time_band"]) for c in cells} != expected):
            raise ValueError(f"{label}の生成契約または要求一覧が一致しません。")
        context = payload.get("context", {})
        for part in (context, context.get("provenance", {})):
            for key in ("state_table", "source_log", "sensor_map", "input_preparation", "selection_manifest"):
                if (isinstance(part.get(key), str) and key + "_sha256" in part
                        and sha256(part[key]) != part[key + "_sha256"]):
                    raise ValueError(f"{label}の{key}ハッシュが一致しません。")
            selection = part.get("selection_manifest")
            if isinstance(selection, dict) and sha256(selection["path"]) != selection["sha256"]:
                raise ValueError(f"{label}の選定記録が一致しません。")
        if "input_preparation" in context:
            preparation = read_json(context["input_preparation"])
            files = preparation.get("files")
            if not isinstance(files, dict) or not files:
                raise ValueError(f"{label}の前処理記録が不完全です。")
            for name, expected_hash in files.items():
                if sha256(name) != expected_hash:
                    raise ValueError(f"{label}の前処理入力が一致しません。")
        runtime = payload["runtime"]
        if runtime.get("model_name") != protocol["aruba"]["selection_model"]:
            raise ValueError(f"{label}のモデルがreleaseと一致しません。")
        if "method" in plan and plan["method"] != context.get("method"):
            raise ValueError(f"{label}の手法が生成契約と一致しません。")
        runtime = {key: runtime.get(key) for key in ("provider", "model_name", "temperature", "region_name", "max_tokens")}
        for cell in cells:
            band = cell["time_band"]
            prompt = payload["requests"][f"state_transition_{band}.json" if mode_names else band]
            request = {"runtime": runtime, "messages": [{"role": "user", "content": prompt}]}
            if cell["request_sha256"] != digest(request):
                raise ValueError(f"{label}の要求ハッシュが一致しません。")
        plans.append((label, directory, mode_names, cells))
    return plans


def request_rows(plans, running):
    rows = []
    rates = Rates()
    for label, directory, mode_names, cells in plans:
        requests = directory / "requests"
        release_id = read_json(directory / "generation_plan.json")["release"]
        for cell in cells:
            band, run = cell["time_band"], cell["run"]
            group = f"run{run}_state_transition_{band}" if mode_names else f"run{run}_{band}"
            response_paths = sorted(requests.glob(f"{group}_attempt*_response.json"))
            responses = [read_json(path) for path in response_paths]
            integrity = True
            for path, response in zip(response_paths, responses):
                request_path = path.with_name(path.name.replace("_response.json", ".json"))
                try:
                    request = read_json(request_path)
                    if (request.get("sha256") != cell["request_sha256"]
                            or digest(request.get("payload")) != cell["request_sha256"]
                            or response.get("formal_release_sha256") != release_id):
                        integrity = False
                except (OSError, ValueError, TypeError):
                    integrity = False
            pending = requests / f"{group}.pending"
            state = "未実行"
            if responses:
                last = responses[-1]
                if last.get("status") == "response_received":
                    if last.get("failure_class"):
                        state = "失敗"
                    else:
                        try:
                            parsed = json.loads(last["processed_response"])
                            state = ("空結果" if not parsed else "正常") if isinstance(parsed, list) else "要確認"
                        except (KeyError, ValueError, TypeError):
                            state = "要確認"
                else:
                    if last.get("status") in {"service_error", "pre_send_failure"}:
                        state = "失敗" if not last.get("retryable") or len(responses) >= 2 else (
                            "再試行待ち" if running else "未実行"
                        )
                    else:
                        state = "要確認"
            if not integrity:
                state = "要確認"
            elif pending.exists():
                try:
                    marker = read_json(pending)
                    response = requests / f"{marker.get('request', '')}_response.json"
                    if not response.is_file():
                        state = "処理中・未確定" if running else "pending"
                except (OSError, ValueError, TypeError):
                    state = "処理中・未確定" if running else "pending"
            row = {"手法": label, "run": run, "時間帯": band, "状態": state, "試行": 0,
                   "pending": int(state in {"pending", "処理中・未確定"}),
                   "input_tokens": 0, "output_tokens": 0, "missing_usage": 0, "usd": 0.0,
                   "timed_responses": 0, "response_seconds": 0.0}
            if integrity:
                for response in responses:
                    if response.get("status") == "pre_send_failure":
                        continue
                    row["試行"] += 1
                    usage = response.get("usage") or {}
                    incoming, outgoing = usage.get("prompt_tokens"), usage.get("response_tokens")
                    if isinstance(incoming, int) and isinstance(outgoing, int) and incoming >= 0 and outgoing >= 0:
                        row["input_tokens"] += incoming
                        row["output_tokens"] += outgoing
                        row["usd"] += rates.cost(incoming, outgoing)
                    else:
                        row["missing_usage"] += 1
                    duration = response.get("duration_sec")
                    if isinstance(duration, (float, int)) and duration >= 0:
                        row["timed_responses"] += 1
                        row["response_seconds"] += duration
            rows.append(row)
    return rows


def response_statuses(plans):
    statuses = []
    for _, directory, _, _ in plans:
        try:
            statuses.append(read_json(directory / "generation_status.json"))
        except (OSError, ValueError, TypeError):
            statuses.append({})
    return statuses


def generation_complete(plans):
    statuses = response_statuses(plans)
    if not statuses or not all(status.get("processing_complete") is True and
                               status.get("generation_complete") is True and not status.get("failures")
                               for status in statuses):
        return False
    try:
        status, _, _ = generation_summary(request_rows(plans, False), statuses, active=False)
        return status == "正常完了"
    except (OSError, KeyError, TypeError, ValueError):
        return False


def render_plan_status(release, methods):
    try:
        return check_plans(release, methods)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        with st.expander("準備記録を確認"):
            st.warning(redact_text(str(exc)))
        return None


@st.fragment(run_every=4)
def render_progress(plans, lock, log, key):
    try:
        running = lock_in_use(lock)
        state_key = f"downstream_running_{key}_{lock}"
        previous_running = st.session_state.get(state_key)
        st.session_state[state_key] = running
        if previous_running is not None and previous_running != running:
            st.rerun()
        rows = request_rows(plans, running)
        state, (done, total), details = generation_summary(
            rows, response_statuses(plans), active=running, stopping=(lock.parent / "stop.request").exists(),
        )
        st.progress(done / total, text=f"{state}　{done} / {total} 要求")
        st.caption(" · ".join(f"{label} {value}" for label, value in details.items()))
        with st.expander("要求別の進捗とログ"):
            group = st.selectbox("使用量の内訳", ["手法", "run", "時間帯"], key=f"{key}_usage_group")
            frame = pd.DataFrame(rows)
            metrics = ["試行", "input_tokens", "output_tokens", "missing_usage", "usd"]
            st.dataframe(frame.groupby(group)[metrics].sum().reset_index(), hide_index=True, width="stretch")
            st.dataframe(frame, hide_index=True, width="stretch")
            if log.is_file():
                from app.evaluation7_formal import _tail_log
                st.code(_tail_log(log), language="text")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        st.warning(f"進捗を表示できません。{redact_text(str(exc))}")


release_running = lock_in_use
