#!/usr/bin/env python3
"""Create Hestia generation contracts or run generation only; never score."""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import nullcontext
import fcntl
import json
import os
import re
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "Hestia/src"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, choices=("contracts", "verify", "extract"))
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--model-id")
    parser.add_argument("--all-models", action="store_true")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--train-days", type=int, nargs="+", help="selected release-bound training durations")
    parser.add_argument("--lock-fd", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--allow-api", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.workers <= 16:
        parser.error("--workers must be between 1 and 16")
    if args.all_models and args.model_id:
        parser.error("--all-models and --model-id are mutually exclusive")
    if args.train_days and args.stage != "extract":
        parser.error("--train-days is only supported for extraction")
    if args.stage in {"contracts", "verify"} and (
        args.allow_api or os.environ.get("BPM_ALLOW_EXTERNAL_API")
    ):
        raise ValueError("offline contract preparation refuses API permission")
    from smart_home_sim.experiments.artifacts import read_json
    from smart_home_sim.experiments.plan import ExperimentPlan
    from smart_home_sim.experiments.h1_source import analysis_plan_from_h1
    from smart_home_sim.experiments.research import (
        FormalGenerationIncomplete,
        extract,
        verify_prepared,
    )

    from src.behavior_pattern_mining.evaluation.evaluation9_formal import validate_plan
    from src.behavior_pattern_mining.generation_release import active_release, sha256
    from src.behavior_pattern_mining.llm.client import (
        LLMRuntimeConfig,
        approximate_bedrock_input_tokens,
    )
    from src.behavior_pattern_mining.llm.pattern_extractor import (
        MAX_PARSE_RETRIES,
        build_user_message,
        find_mode_json_files,
        mode_label_from_path,
    )
    from src.behavior_pattern_mining.llm.prompt_states import table_state_ids
    from src.behavior_pattern_mining.llm.provenance import (
        confirmed_failure,
        ensure_generation_contract,
        generation_contract,
        request_payload,
    )
    from src.behavior_pattern_mining.llm.formal_generation import InvalidGenerationResponse, prepare_call
    from src.behavior_pattern_mining.generation_release import digest
    from src.behavior_pattern_mining.llm.result_paths import result_name_for_model

    release = active_release()
    if not release:
        raise ValueError("a verified release is required")
    protocol = release["payload"]["protocol"]
    namespace = protocol["protocol_id"]
    inputs, results = args.inputs.resolve(), args.results.resolve()
    if namespace not in inputs.parts or namespace not in results.parts:
        raise ValueError("input and results paths must include the release namespace")
    status = read_json(inputs / "preparation_status.json")
    if status.get("release") != release["sha256"] or status.get("complete") is not True:
        raise ValueError("Hestia inputs are incomplete or belong to another release")
    worker = read_json(Path(status["h1_root"]) / "full_worker.json")
    plan = analysis_plan_from_h1(ExperimentPlan.model_validate(worker["plan"]), release)
    policy = protocol["hestia"]
    if args.train_days and (len(set(args.train_days)) != len(args.train_days) or
                            not set(args.train_days).issubset(policy["train_days"])):
        raise ValueError("selected durations must be unique and belong to the release")
    validate_plan(plan.model_dump(mode="json"), release, policy["train_days"])
    relative_runs = [
        Path("windows") / f"train_{days}d" / "runs" / condition.id / f"seed_{seed}"
        for days in policy["train_days"]
        for condition in plan.conditions
        for seed in plan.seeds
    ]
    if len(relative_runs) != 72 or len(set(relative_runs)) != 72:
        raise ValueError("Hestia input grid is not exactly 72 conditions")
    if len(status.get("completed", [])) != 72 or set(status["completed"]) != {
        str(p) for p in relative_runs
    }:
        raise ValueError("Hestia preparation status does not match the fixed grid")
    actual = {
        p.parent.relative_to(inputs) for p in (inputs / "windows").rglob("run.json")
    }
    if actual != set(relative_runs):
        raise ValueError("Hestia prepared runs are missing or unexpected")
    models = protocol["models"] if args.stage != "extract" or args.all_models else [args.model_id]
    if args.stage == "extract":
        if protocol.get("approval_status", "").startswith("pending"):
            raise ValueError(
                "candidate release requires model approval and a new verified release"
            )
        if not args.allow_api or os.environ.get("BPM_ALLOW_EXTERNAL_API") != "1":
            raise ValueError("formal generation requires explicit API authorization")
        if not args.all_models and (args.model_id not in protocol["models"]
            or os.environ.get("BEDROCK_MODEL_ID") != args.model_id):
            raise ValueError(
                "requested model does not match the release and environment"
            )
    results.mkdir(parents=True, exist_ok=True)
    lock_path = results / ".generation.lock"
    lock_context = lock_path.open("a") if args.lock_fd is None else nullcontext(args.lock_fd)
    with lock_context as lock:
        if args.lock_fd is not None and not os.path.samestat(os.fstat(lock), lock_path.stat()):
            raise ValueError("inherited generation lock does not match the results directory")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stop = results / ".generation.stop"
        if args.stage == "extract" and args.lock_fd is None:
            stop.unlink(missing_ok=True)
        rows = []
        for model in models:
            runtime = protocol["runtime"]
            config = LLMRuntimeConfig(
                provider=runtime["provider"],
                model_name=model,
                temperature=runtime["temperature"],
                region_name=runtime["region_name"],
                max_tokens=runtime["max_tokens"],
            )
            active_release(config)
            for relative in relative_runs:
                run = inputs / relative
                verify_prepared(run)
                run_plan = read_json(run / "run.json")["plan"]
                state = run / "analysis/networks/states.txt"
                table = state.read_text(encoding="utf-8")
                context = {
                    "days": run_plan["train_days"],
                    "K": run_plan["n_states"],
                    "h": run_plan["hamming_threshold"],
                    "max_parse_retries": MAX_PARSE_RETRIES,
                    "allowed_state_ids": table_state_ids(table)
                    + (["その他"] if "その他\t" in table else []),
                    "state_table": str(state.resolve()),
                    "state_table_sha256": sha256(state),
                    "input_preparation": str((run / "prepared.json").resolve()),
                    "input_preparation_sha256": sha256(run / "prepared.json"),
                }
                modes = find_mode_json_files(run / "analysis/networks")
                template = (run / "analysis/prompt.md").read_text(encoding="utf-8")
                prompts = {
                    p.name: build_user_message(
                        template, p.read_text(encoding="utf-8"), mode_label_from_path(p)
                    )
                    for p in modes
                }
                contract = generation_contract(config, prompts, context)
                artifact = results / result_name_for_model(model) / relative
                directory = artifact / "predictions/llm"
                if args.stage == "contracts":
                    if directory.exists() and any(
                        p.name != "generation_contract.json"
                        for p in directory.iterdir()
                    ):
                        raise ValueError(
                            "contract destination already contains generation artifacts"
                        )
                    ensure_generation_contract(directory, contract)
                else:
                    if not (directory / "generation_contract.json").is_file():
                        raise ValueError("pre-created generation contract is missing")
                    ensure_generation_contract(directory, contract, read_only=True)
                    for pending in (directory / "requests").glob("*.pending"):
                        saved = read_json(pending)
                        request = saved.get("request", "")
                        group = pending.stem
                        identity = re.fullmatch(r"run(\d+)_state_transition_(.+)", group)
                        band = group.rsplit("_", 1)[-1]
                        mode_name = f"state_transition_{band}.json"
                        if (not identity or int(identity.group(1)) not in protocol["run_ids"] or
                            not request.startswith(group + "_attempt") or Path(request).name != request or
                            mode_name not in prompts or
                            not (pending.parent / f"{request}_response.json").is_file()):
                            raise RuntimeError(f"unresolved pending request: {pending}")
                        expected = digest(request_payload(config, prompts[mode_name]))
                        if saved.get("request_sha256") != expected or saved.get("formal_release_sha256") != release["sha256"]:
                            raise ValueError(f"pending request does not match the contract: {pending}")
                        try:
                            prepare_call(directory, request, release, expected, context["allowed_state_ids"])
                        except InvalidGenerationResponse:
                            confirmed_failure(directory, request, release, read_only=True, allow_durable_pending=True)
                for band, message in prompts.items():
                    rows.append(
                        {
                            "model": model,
                            "condition": str(relative),
                            "band": band,
                            "characters": len(message),
                            "utf8_bytes": len(message.encode("utf-8")),
                            "estimated_input_tokens": approximate_bedrock_input_tokens(
                                [{"role": "user", "content": message}]
                            ),
                            "runs": policy["llm_runs"],
                            "contract_sha256": contract["sha256"],
                        }
                    )
        if args.stage == "contracts":
            if len(rows) != 72 * 4 * len(models):
                raise ValueError("contract request grid is incomplete")
            report = {
                "release": release["sha256"],
                "contracts": len(relative_runs) * len(models),
                "requests": len(rows) * policy["llm_runs"],
                "sent": 0,
                "rows": rows,
            }
            target = results / "contract_preparation.json"
            if target.exists() and read_json(target) != report:
                raise ValueError("existing contract report differs")
            if not target.exists():
                with target.open("x", encoding="utf-8") as f:
                    json.dump(report, f, ensure_ascii=False, indent=2)
                    f.write("\n")
            print(
                f"verified {report['contracts']} contracts, {report['requests']} unsent requests"
            )
            return
        if args.stage == "verify":
            if len(rows) != 72 * 4 * len(models):
                raise ValueError("contract request grid is incomplete")
            print(f"verified {72 * len(models)} contracts, {len(rows) * policy['llm_runs']} requests; no API")
            return
        from src.behavior_pattern_mining.generation_release import atomic_write_text
        status_file = results / "generation_batch_status.json"
        selected_runs = [relative for relative in relative_runs
                         if not args.train_days or int(relative.parts[1].removeprefix("train_").removesuffix("d")) in args.train_days]
        queue = iter((model, relative) for relative in selected_runs for model in models)
        completed, incomplete, active = [], [], {}
        fatal = None

        def save_status(state, error=None):
            payload = {"release": release["sha256"], "models": models,
                       "days": args.train_days or policy["train_days"], "workers": args.workers, "state": state,
                       "total_conditions": len(models) * len(selected_runs),
                       "completed": completed, "incomplete": incomplete,
                       "active": list(active.values()), "error": str(error) if error else None,
                       "processing_complete": state == "processed",
                       "generation_complete": state == "processed" and not incomplete}
            atomic_write_text(status_file, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

        def request_stop(_signum, _frame):
            stop.touch()

        old_handlers = {sig: signal.signal(sig, request_stop) for sig in (signal.SIGINT, signal.SIGTERM)}
        try:
            with ThreadPoolExecutor(max_workers=args.workers) as executor:
                try:
                    while True:
                        while len(active) < args.workers and not stop.exists():
                            item = next(queue, None)
                            if item is None:
                                break
                            model, relative = item
                            future = executor.submit(extract, inputs / relative, ROOT,
                                results / result_name_for_model(model) / relative, model, stop)
                            active[future] = {"model": model, "condition": str(relative)}
                        save_status("running")
                        if not active:
                            break
                        done, _ = wait(active, return_when=FIRST_COMPLETED)
                        for future in done:
                            identity = active.pop(future)
                            try:
                                future.result()
                            except FormalGenerationIncomplete:
                                incomplete.append(identity)
                            except InterruptedError as exc:
                                if not stop.exists():
                                    fatal = exc
                                    stop.touch()
                            except BaseException as exc:
                                if fatal is None:
                                    fatal = exc
                                stop.touch()
                            else:
                                completed.append(identity)
                except BaseException:
                    stop.touch()
                    raise
            state = "failed" if fatal else "cancelled" if stop.exists() else "processed"
            save_status(state, fatal)
            if fatal:
                raise fatal
            if incomplete:
                raise RuntimeError(f"generation processed with {len(incomplete)} incomplete conditions")
        finally:
            for sig, previous in old_handlers.items():
                signal.signal(sig, previous)


if __name__ == "__main__":
    main()
