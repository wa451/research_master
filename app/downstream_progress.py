"""Read downstream generation plans and durable request progress for the dashboard."""
from collections import Counter
import json
from pathlib import Path

import streamlit as st

from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock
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
                    state = "再試行待ち" if running and last.get("retryable") else "要確認"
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
            rows.append({"手法": label, "run": run, "時間帯": band, "状態": state, "試行": len(responses)})
    return rows


def release_running(lock):
    if not lock.parent.is_dir():
        return False
    try:
        with exclusive_lock(lock):
            return False
    except RuntimeError:
        return True


def render_plan_status(release, methods):
    try:
        frozen = verified_release(release)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        st.warning(f"releaseを確認できません: {exc}")
        return None
    st.success("releaseは確認済みです。再度のrelease準備は不要です。")
    try:
        plans = check_plans(release, methods, frozen)
    except FileNotFoundError:
        st.info("生成契約は未準備です。準備ボタンを実行してください。")
        return None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        st.warning(f"生成契約を確認できません: {exc}")
        return None
    st.success("生成契約と要求一覧は確認済みです。再度の契約準備は不要です。")
    st.caption("選定結果と保存済み応答を含め、開始時に再検証します。")
    return plans


@st.fragment(run_every=3)
def render_progress(plans, lock, log):
    st.markdown("#### 生成の進捗")
    try:
        running = release_running(lock)
        state_key = f"downstream_running_{lock}"
        previous_running = st.session_state.get(state_key)
        st.session_state[state_key] = running
        if previous_running is not None and previous_running != running:
            st.rerun()
        rows = request_rows(plans, running)
        counts = Counter(row["状態"] for row in rows)
        processed = counts["正常"] + counts["空結果"] + counts["失敗"]
        st.progress(processed / len(rows), text=f"応答処理 {processed} / {len(rows)} 要求")
        columns = st.columns(5)
        for column, label, value in zip(columns, ("未実行", "処理中・未確定", "正常・空結果", "失敗", "pending・要確認"),
                                        (counts["未実行"], counts["処理中・未確定"], counts["正常"] + counts["空結果"],
                                         counts["失敗"], counts["pending"] + counts["要確認"] + counts["再試行待ち"])):
            column.metric(label, value)
        st.caption(f"記録された送信試行 {sum(row['試行'] for row in rows)}回 · 約3秒ごとに更新")
        complete = all((directory / "generation_status.json").is_file()
                       and read_json(directory / "generation_status.json").get("processing_complete") is True
                       and read_json(directory / "generation_status.json").get("generation_complete") is True
                       for _, directory, _, _ in plans)
        if running:
            st.info("同じreleaseの処理が進行中です。応答受信後にrun別ファイルを保存します。")
        elif complete and counts["失敗"] == 0 and processed == len(rows):
            st.success("すべての要求とrun出力が完了しています。")
        elif processed == len(rows) and counts["失敗"]:
            st.warning("すべての応答を処理しました。失敗した要求の記録を確認してください。")
        elif counts["pending"] or counts["要確認"]:
            st.warning("送信状態や保存記録の確認が必要な要求があります。")
        elif processed == len(rows):
            st.warning("応答は保存済みです。run出力の完了記録を確認してください。")
        else:
            st.caption("停止中です。保存済みの記録から進捗を表示しています。")
        with st.expander("要求別の進捗とログ"):
            st.dataframe(rows, hide_index=True, width="stretch")
            if log.is_file():
                from app.utils import redact_text
                st.code(redact_text("\n".join(log.read_text(encoding="utf-8").splitlines()[-60:])))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        st.warning(f"進捗を表示できません: {exc}")
