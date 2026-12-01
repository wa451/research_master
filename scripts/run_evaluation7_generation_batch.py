#!/usr/bin/env python3
"""Generate the independent evaluation-7 grid without invoking scoring."""
from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import nullcontext
import fcntl
import math
import signal
from threading import Lock
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.behavior_pattern_mining.generation_release import active_release, digest, read_json
from src.behavior_pattern_mining.llm import pattern_extractor
from src.behavior_pattern_mining.llm.formal_generation import prepare_call
from src.behavior_pattern_mining.llm.provenance import confirmed_failure, formal_send_gate, request_payload
from src.behavior_pattern_mining.evaluation.evaluation7_formal import (
    MAX_WORKERS, OPUS_MODEL, OPUS_PRIORITY_CONDITION, condition_name, conditions, data_root, exclusive_lock, protocol_of,
    verify_release, verify_saved, write_json,
)
from src.behavior_pattern_mining.evaluation.evaluation7_monitor import Rates, ledger_progress


def verify_processed_failure(directory, release, config, k, h):
    """Validate every cell before treating a rejected response as continuable."""
    directory = Path(directory)
    protocol = release["payload"]["protocol"]
    contract = json.loads((directory / "generation_contract.json").read_text(encoding="utf-8"))
    payload = contract["payload"]
    if contract["sha256"] != digest(payload) or payload.get("formal_release_sha256") != release["sha256"]:
        raise ValueError("generation contract or release mismatch")
    context = payload["context"]
    if (context.get("K"), context.get("h"), context.get("days")) != (k, h, 14):
        raise ValueError("generation condition mismatch")
    status = json.loads((directory / "generation_status.json").read_text(encoding="utf-8"))
    expected_condition = {"K": k, "h": h, "days": 14}
    if (status.get("model"), status.get("method"), status.get("condition"), status.get("expected_runs")) != (
        config.model_name, "proposed", expected_condition, protocol["run_ids"]
    ) or status.get("processing_complete") is not True or status.get("generation_complete") is not False:
        raise ValueError("generation status does not describe this completed grid")
    requests = directory / "requests"
    if list(requests.glob("*.pending")):
        raise RuntimeError("unresolved pending request")
    failures = []
    for run in protocol["run_ids"]:
        row = json.loads((directory / f"generation_run_status_{run}.json").read_text(encoding="utf-8"))
        if (row.get("model"), row.get("method"), row.get("condition"), row.get("run")) != (
            config.model_name, "proposed", expected_condition, run
        ) or row.get("processing_complete") is not True:
            raise ValueError("run status mismatch")
        cells = row["time_bands"]
        if len(cells) != len(protocol["time_bands"]) or {c["time_band"] for c in cells} != set(protocol["time_bands"]):
            raise ValueError("missing or duplicate time bands")
        for cell in cells:
            band = cell["time_band"]
            group = f"run{run}_state_transition_{band}_attempt1"
            prompt = payload["requests"][f"state_transition_{band}.json"]
            expected_request = digest(request_payload(config, prompt))
            for request in requests.glob(f"run{run}_state_transition_{band}_attempt*.json"):
                if request.name.endswith("_response.json"):
                    continue
                saved = json.loads(request.read_text(encoding="utf-8"))
                if saved.get("sha256") != expected_request or digest(saved.get("payload")) != expected_request:
                    raise ValueError("request does not match generation contract")
            if cell["status"] == "success":
                if prepare_call(directory, group, release, expected_request, context["allowed_state_ids"]) is None:
                    raise ValueError("successful cell lacks a saved response")
            elif cell["status"] == "failed":
                failure = confirmed_failure(directory, group, release)
                if any(cell.get(key) != failure.get(key) for key in ("status", "failure_class", "reason", "attempt")):
                    raise ValueError("failure status differs from saved response")
                failures.append({"run": run, **cell})
            else:
                raise ValueError("unknown cell status")
    if not failures or failures != status.get("failures"):
        raise ValueError("failure summary mismatch")
    return failures


class StopBeforeSend(Exception):
    pass


def run_grid(release, config, inputs, results, status_path=None, *, workers=1, cancellation=None, budget_check=None,
             priority_only=False, verified_completed=()):
    if not 1 <= workers <= MAX_WORKERS:
        raise ValueError(f"並列数は1〜{MAX_WORKERS}です。")
    protocol = protocol_of(release)
    failures = []
    active = set()
    order = list(conditions(protocol))
    if priority_only:
        if protocol["models"] != [OPUS_MODEL] or OPUS_PRIORITY_CONDITION not in order:
            raise ValueError("優先条件の生成はOpusのK=15、h=0専用です。")
        order = [OPUS_PRIORITY_CONDITION]
    completed = {(k, h): {"K": k, "h": h, "generation_complete": True}
                 for k, h in order if (k, h) in verified_completed}
    stop_lock = Lock()
    stop_reason = None
    fatal = None

    def save_status(state, error=None):
        processed = state == "processed"
        status = {"release": release["sha256"], "model": config.model_name, "state": state,
                  "processing_complete": processed, "generation_complete": processed and not failures,
                  "workers": workers, "active_conditions": [list(pair) for pair in sorted(active)],
                  "conditions": [completed[cell] for cell in order if cell in completed],
                  "failures": sorted(failures, key=lambda row: (row["K"], row["h"], row["run"], row["time_band"]))}
        if error:
            status["error"] = str(error)
        if status_path is not None:
            status_path.parent.mkdir(parents=True, exist_ok=True)
            write_json(status_path, status)
        return status

    def should_stop(*, check_budget=False):
        nonlocal stop_reason
        with stop_lock:
            if not stop_reason and cancellation and cancellation():
                stop_reason = "cancelled"
            if not stop_reason and check_budget and budget_check and budget_check():
                stop_reason = "budget"
            return stop_reason

    def before_send():
        if should_stop(check_budget=True):
            raise StopBeforeSend()

    def run_condition(k, h):
        nonlocal stop_reason, fatal
        token = formal_send_gate.set(before_send)
        target = results / condition_name(k, h)
        try:
            try:
                pattern_extractor.main(days=14, n_states=k, hamming_threshold=h,
                    dataset_name="aruba_individual", run_ids=protocol["run_ids"],
                    input_modes_dir=inputs / target.name, output_dir=target,
                    expected_model_id=protocol["models"][0])
            except pattern_extractor.GenerationIncomplete:
                return verify_processed_failure(target, release, config, k, h)
            return []
        except StopBeforeSend:
            return None
        except BaseException as exc:
            with stop_lock:
                fatal = exc if fatal is None else fatal
                stop_reason = "failed"
            return None
        finally:
            formal_send_gate.reset(token)

    if status_path is not None and status_path.exists():
        previous = json.loads(status_path.read_text(encoding="utf-8"))
        if (previous.get("release"), previous.get("model")) != (release["sha256"], config.model_name):
            raise ValueError("batch status belongs to a different release or model")
    save_status("running")
    with ThreadPoolExecutor(max_workers=workers) as executor:
        try:
            remaining = (cell for cell in order if cell not in completed)
            inflight = {}
            while True:
                while len(inflight) < workers and not should_stop():
                    cell = next(remaining, None)
                    if cell is None:
                        break
                    active.add(cell)
                    inflight[executor.submit(run_condition, *cell)] = cell
                save_status("running")
                if not inflight:
                    break
                done, _ = wait(inflight, return_when=FIRST_COMPLETED)
                for future in done:
                    k, h = inflight.pop(future)
                    active.remove((k, h))
                    errors = future.result()
                    if errors is not None:
                        completed[k, h] = {"K": k, "h": h, "generation_complete": not errors}
                        failures.extend({"K": k, "h": h, **failure} for failure in errors)
        except BaseException:
            with stop_lock:
                stop_reason = "failed"
            raise
    if fatal:
        save_status("failed", fatal)
        raise fatal
    if len(completed) == len(order):
        return save_status("processed")
    return save_status(stop_reason or "cancelled")


def _lock_context(path, descriptor):
    if descriptor is None:
        return exclusive_lock(path)
    if not os.path.samestat(os.fstat(descriptor), path.stat()):
        raise ValueError("正式実行ロックがreleaseと一致しません。")
    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return nullcontext()


def run_web_release(args):
    directory = args.web_release.resolve()
    if ROOT != directory / "source":
        raise ValueError("Web正式バッチは指定releaseの凍結ソースから実行してください。")
    workspace_lock = (nullcontext() if args.verify else
                      _lock_context(directory.parent / "generation.lock", args.workspace_lock_fd))
    with workspace_lock, _lock_context(directory / "run.lock", args.lock_fd):
        status_path = directory / ("priority_batch_status.json" if args.priority_condition else "batch_status.json")
        if not args.verify:
            if os.environ.get("BPM_ALLOW_EXTERNAL_API") != "1" or os.environ.get("BPM_EVALUATION7_OFFLINE") == "1":
                raise RuntimeError("正式生成の実API送信が許可されていません。")
            if (args.confirm_release != directory.name
                    or os.environ.get("BPM_GENERATION_RELEASE") != str(directory / "freeze_manifest.json")):
                raise ValueError("正式開始の確認またはrelease固定が一致しません。")
        try:
            release, plan = verify_release(directory)
            protocol = protocol_of(release)
            if read_json(directory / "ready.json")["release"] != release["sha256"]:
                raise ValueError("正式releaseの準備記録が一致しません。")
            if args.priority_condition and protocol["models"] != [OPUS_MODEL]:
                raise ValueError("優先条件の生成はOpusのK=15、h=0専用です。")
            if args.priority_condition:
                selected = [cell for cell in plan["cells"] if (cell["K"], cell["h"]) == OPUS_PRIORITY_CONDITION]
                if len(selected) != 20:
                    raise ValueError("Opusの優先条件には20要求が必要です。")
                scope = {**plan, "cells": selected}
            else:
                scope = plan
        except Exception as exc:
            if not args.verify:
                protocol_file = directory / "freeze_manifest.json"
                model = read_json(protocol_file)["payload"]["protocol"]["models"][0] if protocol_file.is_file() else None
                write_json(status_path, {"release": directory.name, "model": model,
                           "state": "failed", "error": str(exc), "processing_complete": False,
                           "generation_complete": False})
            raise
        if args.verify:
            verified = verify_saved(directory, release, plan)
            rows = ledger_progress(directory, release, scope, Rates())
            print(f"検証完了: {release['sha256']} / {len(rows)}要求 / "
                  f"正常 {sum(row['状態'] in ('正常', '空結果') for row in rows)} / "
                  f"未実行 {sum(row['状態'] == '未実行' for row in rows)} / "
                  f"pending {sum(row['pending'] for row in rows)} / "
                  f"試行記録 {sum(row['attempts'] for row in rows)} / "
                  f"統合済み条件 {len(verified)} / 実APIなし")
            return 0
        if not args.rates:
            raise ValueError("正式生成の料金設定が必要です。")
        rates = Rates(*args.rates)
        if args.budget is not None and (not math.isfinite(args.budget) or args.budget <= 0):
            raise ValueError("概算停止額は正の有限値で指定してください。")
        config = runtime_config_from_environment()
        if config.model_name != protocol["models"][0]:
            raise ValueError("実行モデルがreleaseと一致しません。")
        active_release(config)
        stop = directory / "stop.request"
        base = data_root(directory, release)
        write_json(directory / "rates.json", {"rates": vars(rates), "budget": args.budget})
        def mark_stop(_signum, _frame):
            stop.touch()
        signal.signal(signal.SIGTERM, mark_stop)
        signal.signal(signal.SIGINT, mark_stop)
        try:
            verified = verify_saved(directory, release, plan, repair=True)
        except Exception as exc:
            write_json(status_path, {"release": release["sha256"], "model": config.model_name,
                       "state": "failed", "error": str(exc), "processing_complete": False,
                       "generation_complete": False})
            raise
        budget_check = None
        if args.budget is not None:
            def budget_check():
                return sum(row["usd"] for row in ledger_progress(directory, release, plan, rates, running=True)) >= args.budget
        status = run_grid(release, config, base / "inputs", base / "results", status_path,
                          workers=args.workers, cancellation=stop.exists, budget_check=budget_check,
                          priority_only=args.priority_condition,
                          verified_completed=verified if protocol["models"] == [OPUS_MODEL] else ())
        print(json.dumps(status, ensure_ascii=False))
        return 0 if status["generation_complete"] or status["state"] in {"cancelled", "budget"} else 1


def runtime_config_from_environment():
    from src.behavior_pattern_mining.llm.client import resolve_llm_runtime_config
    from experiment_config import BEDROCK_REGION, BEDROCK_MODEL_ID, BEDROCK_MAX_TOKENS, LLM_TEMPERATURE
    return resolve_llm_runtime_config(default_provider="bedrock", gemini_model_name="unused",
        temperature=LLM_TEMPERATURE, bedrock_region=BEDROCK_REGION, bedrock_model_id=BEDROCK_MODEL_ID,
        bedrock_max_tokens=BEDROCK_MAX_TOKENS, bedrock_estimated_output_tokens=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs-root", type=Path)
    parser.add_argument("--results-root", type=Path)
    parser.add_argument("--batch-status", type=Path)
    parser.add_argument("--web-release", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--priority-condition", action="store_true",
                        help="Only the 20 requests for the frozen Opus K=15, h=0 condition.")
    parser.add_argument("--lock-fd", type=int)
    parser.add_argument("--workspace-lock-fd", type=int)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--confirm-release")
    parser.add_argument("--rates", type=float, nargs=4)
    parser.add_argument("--budget", type=float)
    args = parser.parse_args()
    if args.web_release is not None:
        return run_web_release(args)
    if not all((args.inputs_root, args.results_root, args.batch_status)):
        parser.error("legacy mode requires --inputs-root, --results-root and --batch-status")
    if (args.verify or args.priority_condition or args.lock_fd is not None or args.workspace_lock_fd is not None
            or args.workers != 1 or args.confirm_release or args.rates or args.budget):
        parser.error("Web controls require --web-release")
    config = runtime_config_from_environment()
    release = active_release(config)
    if not release or config.model_name != release["payload"]["protocol"]["models"][0]:
        raise ValueError("the formal release and generation model must match")
    if os.environ.get("BPM_ALLOW_EXTERNAL_API") != "1":
        raise RuntimeError("formal generation is disabled")
    result = run_grid(release, config, args.inputs_root.resolve(), args.results_root.resolve(), args.batch_status.resolve())
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["generation_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
