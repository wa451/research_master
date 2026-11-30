#!/usr/bin/env python3
"""Create Hestia generation contracts or run generation only; never score."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "Hestia/src"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, choices=("contracts", "extract"))
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--model-id")
    parser.add_argument("--allow-api", action="store_true")
    args = parser.parse_args()
    if args.stage == "contracts" and (
        args.allow_api or os.environ.get("BPM_ALLOW_EXTERNAL_API")
    ):
        raise ValueError("offline contract preparation refuses API permission")
    from smart_home_sim.experiments.artifacts import read_json
    from smart_home_sim.experiments.plan import ExperimentPlan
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
        ensure_generation_contract,
        generation_contract,
    )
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
    plan = ExperimentPlan.model_validate(worker["plan"])
    policy = protocol["hestia"]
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
    models = protocol["models"] if args.stage == "contracts" else [args.model_id]
    if args.stage == "extract":
        if protocol.get("approval_status", "").startswith("pending"):
            raise ValueError(
                "candidate release requires model approval and a new verified release"
            )
        if not args.allow_api or os.environ.get("BPM_ALLOW_EXTERNAL_API") != "1":
            raise ValueError("formal generation requires explicit API authorization")
        if (
            args.model_id not in protocol["models"]
            or os.environ.get("BEDROCK_MODEL_ID") != args.model_id
        ):
            raise ValueError(
                "requested model does not match the release and environment"
            )
    results.mkdir(parents=True, exist_ok=True)
    with (results / ".generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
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
        incomplete = []
        model = args.model_id
        for relative in relative_runs:
            try:
                extract(
                    inputs / relative,
                    ROOT,
                    results / result_name_for_model(model) / relative,
                    model,
                )
            except FormalGenerationIncomplete:
                incomplete.append(str(relative))
        if incomplete:
            raise RuntimeError(
                f"generation processed with {len(incomplete)} incomplete conditions"
            )


if __name__ == "__main__":
    main()
