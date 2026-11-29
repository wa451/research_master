#!/usr/bin/env python3
"""Generate the independent evaluation-7 grid without invoking scoring."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.behavior_pattern_mining.generation_release import active_release, digest
from src.behavior_pattern_mining.llm import pattern_extractor
from src.behavior_pattern_mining.llm.formal_generation import prepare_call
from src.behavior_pattern_mining.llm.provenance import confirmed_failure, request_payload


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


def run_grid(release, config, inputs, results, status_path=None):
    protocol = release["payload"]["protocol"]
    failures = []
    conditions = []
    def save_status(processing_complete=False):
        status = {"release": release["sha256"], "model": config.model_name,
                  "processing_complete": processing_complete,
                  "generation_complete": processing_complete and not failures,
                  "conditions": conditions, "failures": failures}
        if status_path is not None:
            status_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=status_path.parent, delete=False) as stream:
                json.dump(status, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
                temporary = Path(stream.name)
            os.replace(temporary, status_path)
        return status
    if status_path is not None and status_path.exists():
        previous = json.loads(status_path.read_text(encoding="utf-8"))
        if (previous.get("release"), previous.get("model")) != (release["sha256"], config.model_name):
            raise ValueError("batch status belongs to a different release or model")
    save_status()
    for k in protocol["aruba"]["n_states"]:
        for h in protocol["aruba"]["hamming_thresholds"]:
            condition = f"aruba_individual_{k}_{h}_14days"
            target = results / condition
            try:
                pattern_extractor.main(days=14, n_states=k, hamming_threshold=h,
                    dataset_name="aruba_individual", run_ids=protocol["run_ids"],
                    input_modes_dir=inputs / condition, output_dir=target,
                    expected_model_id=protocol["aruba"]["selection_model"])
            except pattern_extractor.GenerationIncomplete:
                failures.extend({"K": k, "h": h, **failure}
                                for failure in verify_processed_failure(target, release, config, k, h))
            conditions.append({"K": k, "h": h, "generation_complete": not any(
                item["K"] == k and item["h"] == h for item in failures)})
            save_status()
    return save_status(processing_complete=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs-root", required=True, type=Path)
    parser.add_argument("--results-root", required=True, type=Path)
    parser.add_argument("--batch-status", required=True, type=Path)
    args = parser.parse_args()
    from src.behavior_pattern_mining.llm.client import resolve_llm_runtime_config
    from experiment_config import BEDROCK_REGION, BEDROCK_MODEL_ID, BEDROCK_MAX_TOKENS, LLM_TEMPERATURE
    config = resolve_llm_runtime_config(default_provider="bedrock", gemini_model_name="unused",
        temperature=LLM_TEMPERATURE, bedrock_region=BEDROCK_REGION, bedrock_model_id=BEDROCK_MODEL_ID,
        bedrock_max_tokens=BEDROCK_MAX_TOKENS, bedrock_estimated_output_tokens=None)
    release = active_release(config)
    if not release or config.model_name != release["payload"]["protocol"]["aruba"]["selection_model"]:
        raise ValueError("the formal release and Sol selection model are required")
    if os.environ.get("BPM_ALLOW_EXTERNAL_API") != "1":
        raise RuntimeError("formal generation is disabled")
    result = run_grid(release, config, args.inputs_root.resolve(), args.results_root.resolve(), args.batch_status.resolve())
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["generation_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
