#!/usr/bin/env python3
"""Offline Hestia token/cost scenarios from verified candidate contract report."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--normal-output-tokens", type=int, default=1000)
    parser.add_argument("--max-output-tokens", type=int, default=8192)
    parser.add_argument(
        "--rates-json",
        type=Path,
        help="Optional local per-million input/output rates by model ID",
    )
    args = parser.parse_args()
    if args.normal_output_tokens < 0 or args.max_output_tokens < 1:
        raise ValueError("invalid output token assumptions")
    report = json.loads(args.report.read_text(encoding="utf-8"))
    rows = report["rows"]
    if (
        report.get("sent") != 0
        or report.get("contracts") != 144
        or report.get("requests") != 2880
        or len(rows) != 576
    ):
        raise ValueError("contract report is incomplete or has unexpected counts")
    if list(args.report.parent.rglob("*.pending")) or list(
        args.report.parent.rglob("*_response.json")
    ):
        raise ValueError(
            "generation activity exists; this is not an unsent contract set"
        )
    from src.behavior_pattern_mining.generation_release import digest
    from src.behavior_pattern_mining.llm.client import approximate_bedrock_input_tokens
    from src.behavior_pattern_mining.llm.result_paths import result_name_for_model

    identities = set()
    for row in rows:
        identity = (row["model"], row["condition"], row["band"])
        if identity in identities:
            raise ValueError("duplicate contract request")
        identities.add(identity)
        contract_path = (
            args.report.parent
            / result_name_for_model(row["model"])
            / row["condition"]
            / "predictions/llm/generation_contract.json"
        )
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        payload = contract["payload"]
        if (
            contract.get("sha256") != digest(payload)
            or contract["sha256"] != row["contract_sha256"]
            or payload.get("formal_release_sha256") != report["release"]
            or payload["runtime"]["model_name"] != row["model"]
        ):
            raise ValueError("contract checksum, release or model mismatch")
        message = payload["requests"][row["band"]]
        tokens = approximate_bedrock_input_tokens(
            [{"role": "user", "content": message}]
        )
        if (
            len(message) != row["characters"]
            or len(message.encode("utf-8")) != row["utf8_bytes"]
            or tokens != row["estimated_input_tokens"]
        ):
            raise ValueError("contract input size report mismatch")
    rates = (
        json.loads(args.rates_json.read_text(encoding="utf-8"))
        if args.rates_json
        else {}
    )
    groups = defaultdict(
        lambda: {
            "requests": 0,
            "input_tokens": 0,
            "max_input_tokens": 0,
            "normal_usd": 0.0,
            "max_usd": 0.0,
        }
    )
    for row in rows:
        model = row["model"]
        parts = Path(row["condition"]).parts
        if (
            len(parts) != 5
            or parts[0] != "windows"
            or parts[2] != "runs"
            or row["runs"] != 5
        ):
            raise ValueError("invalid Hestia contract identity")
        days, condition = parts[1], parts[3]
        rate = rates.get(model)
        if rate is not None:
            high = (
                rate.get("threshold") is not None
                and row["estimated_input_tokens"] > rate["threshold"]
            )
            input_rate = rate["high_input"] if high else rate["input"]
            output_rate = rate["high_output"] if high else rate["output"]
            if (
                not math.isfinite(input_rate)
                or not math.isfinite(output_rate)
                or input_rate < 0
                or output_rate < 0
            ):
                raise ValueError("rates must not be negative")
        for key in (
            (model, "all", "all"),
            (model, "period", days),
            (model, "condition", condition),
        ):
            group = groups[key]
            group["requests"] += row["runs"]
            group["input_tokens"] += row["estimated_input_tokens"] * row["runs"]
            group["max_input_tokens"] = max(
                group["max_input_tokens"], row["estimated_input_tokens"]
            )
            if rate is not None:
                group["normal_usd"] += (
                    row["runs"]
                    * (
                        row["estimated_input_tokens"] * input_rate
                        + args.normal_output_tokens * output_rate
                    )
                    / 1_000_000
                )
                group["max_usd"] += (
                    row["runs"]
                    * (
                        row["estimated_input_tokens"] * input_rate
                        + args.max_output_tokens * output_rate
                    )
                    / 1_000_000
                )
    output = []
    for (model, dimension, value), data in sorted(groups.items()):
        rate = rates.get(model)
        normal = data.pop("normal_usd")
        maximum = data.pop("max_usd")
        result = {
            "model": model,
            "dimension": dimension,
            "value": value,
            **data,
            "normal_output_tokens": data["requests"] * args.normal_output_tokens,
            "max_output_tokens": data["requests"] * args.max_output_tokens,
            "max_send_attempts": data["requests"] * 2,
            "rates": rate,
            "formula": "(input_tokens*input_USD_per_million + output_tokens*output_USD_per_million)/1000000",
        }
        if rate is not None:
            result["scenarios_usd"] = {
                "normal_one": normal,
                "max_one": maximum,
                "normal_two": 2 * normal,
                "max_two": 2 * maximum,
            }
        output.append(result)
    overall = [item for item in output if item["dimension"] == "all"]
    combined = None
    if len(overall) == 2 and all("scenarios_usd" in item for item in overall):
        combined = {
            scenario: sum(item["scenarios_usd"][scenario] for item in overall)
            for scenario in ("normal_one", "max_one", "normal_two", "max_two")
        }
    print(
        json.dumps(
            {
                "release": report["release"],
                "estimates_are_not_billing_guarantees": True,
                "input_method": "110% of serialized UTF-8 bytes plus 32 per request; not model tokenizer",
                "normal_output_tokens_per_request": args.normal_output_tokens,
                "combined_models_usd": combined,
                "groups": output,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
