"""Fail-closed generation contracts. Never infer provenance for old outputs."""

from __future__ import annotations

import hashlib
import json
import os
import fcntl
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]


def digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def generation_contract(config, prompts, context=None):
    from src.behavior_pattern_mining.generation_release import active_release
    formal_release = active_release(config)
    if formal_release:
        bands = {Path(key).stem.replace("state_transition_", "", 1) for key in prompts}
        expected = set(formal_release["payload"]["protocol"]["time_bands"])
        if bands != expected or len(prompts) != len(expected):
            raise ValueError("formal generation requires one input for every time band before any API call")
    runtime = {
        key: getattr(config, key, None)
        for key in (
            "provider",
            "model_name",
            "temperature",
            "region_name",
            "max_tokens",
        )
    }
    if runtime["provider"] == "bedrock":
        from src.behavior_pattern_mining.llm.client import bedrock_runtime_client_config

        transport = bedrock_runtime_client_config()
        runtime["transport"] = {
            "read_timeout": transport.read_timeout,
            "connect_timeout": transport.connect_timeout,
            "retries": transport.retries,
        }
    sources = []
    package = ROOT / "src/behavior_pattern_mining"
    for folder in ("data", "states", "network", "llm", "visualization"):
        sources.extend((package / folder).glob("*.py"))
    sources.extend(
        [
            ROOT / "experiment_config.py",
            ROOT / "configs/default.yaml",
            ROOT / "scripts/run_evaluation6_strict_ablation.py",
        ]
    )
    hashes = {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(sources)
        if path.is_file()
    }
    payload = {
        "schema_version": 1,
        "runtime": runtime,
        "requests": prompts,
        "context": context or {},
        "code_sha256": hashes,
    }
    if formal_release:
        payload["formal_release_sha256"] = formal_release["sha256"]
        payload["formal_protocol_id"] = formal_release["payload"]["protocol"]["protocol_id"]
    return {"sha256": digest(payload), "payload": payload}


def ensure_generation_contract(
    directory, contract, existing_outputs=(), *, read_only=False
):
    """Validate before metadata/output writes; unknown or changed inputs stop reuse."""
    path = Path(directory) / "generation_contract.json"
    namespace = contract["payload"].get("formal_protocol_id")
    if namespace and namespace not in Path(directory).resolve().parts:
        raise ValueError("formal generation must use the new protocol namespace")
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("sha256") != digest(saved.get("payload")) or saved != contract:
            raise ValueError(
                f"generation inputs/config/code changed; use a new output directory: {directory}"
            )
    elif any(Path(output).exists() for output in existing_outputs):
        raise ValueError(
            f"existing outputs have no verified generation contract; use a new output directory: {directory}"
        )
    elif not read_only:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(contract, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


def request_payload(config, prompt):
    return {
        "runtime": {
            key: getattr(config, key, None)
            for key in (
                "provider",
                "model_name",
                "temperature",
                "region_name",
                "max_tokens",
            )
        },
        "messages": [{"role": "user", "content": prompt}],
    }


def save_request(directory, name, config, prompt):
    """Store the actual application request (including retry prompt), without credentials."""
    path = Path(directory) / "requests" / f"{name}.json"
    payload = request_payload(config, prompt)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        json.dumps(
            {"sha256": digest(payload), "payload": payload},
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    if path.exists() and path.read_text(encoding="utf-8") != content:
        raise ValueError(f"refusing to overwrite a different saved request: {path}")
    path.write_text(content, encoding="utf-8")


def original_response(directory, name):
    """Read the unique durable raw provider response for a formal request."""
    group = name.rsplit("_attempt", 1)[0]
    responses = []
    for path in (Path(directory) / "requests").glob(f"{group}_attempt*_response.json"):
        row = json.loads(path.read_text(encoding="utf-8"))
        if row.get("status") == "response_received":
            responses.append(row["raw_response"])
    if len(responses) != 1:
        raise ValueError("expected exactly one durable provider response")
    return responses[0]


def recorded_call(config, prompt, directory, name, call):
    """Preserve returned usage/raw response per application attempt, including failures."""
    from src.behavior_pattern_mining.generation_release import active_release
    from src.behavior_pattern_mining.llm.formal_generation import prepare_call, process_formal_response, mechanical_format
    formal_release = active_release(config)
    if formal_release:
        from src.behavior_pattern_mining.llm.client import BedrockRequestError, _recorded_bedrock_call
        import time
        requests = Path(directory) / "requests"
        requests.mkdir(parents=True, exist_ok=True)
        group = name.rsplit("_attempt", 1)[0]
        request_sha = digest(request_payload(config, prompt))
        contract_path = Path(directory) / "generation_contract.json"
        allowed_state_ids = None
        contract = None
        if contract_path.exists():
            contract = json.loads(contract_path.read_text(encoding="utf-8"))
            if contract.get("sha256") != digest(contract.get("payload")):
                raise ValueError("invalid generation contract checksum")
            allowed_state_ids = contract["payload"].get("context", {}).get("allowed_state_ids")
            if (contract["payload"].get("formal_release_sha256") != formal_release.get("sha256")
                    or not isinstance(allowed_state_ids, list) or not allowed_state_ids
                    or not all(isinstance(value, str) and value for value in allowed_state_ids)):
                raise ValueError("formal generation contract lacks its state table IDs or release")

        def sync_directory():
            descriptor = os.open(requests, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)

        def persist_response(target, payload):
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=requests, delete=False) as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
                temporary = Path(stream.name)
            os.replace(temporary, target)
            sync_directory()

        with (requests / f"{group}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            pending = requests / f"{group}.pending"
            if pending.exists():
                pending_info = json.loads(pending.read_text(encoding="utf-8"))
                pending_name = pending_info.get("request", "")
                response_path = requests / f"{pending_name}_response.json"
                if (not pending_name.startswith(group + "_attempt") or
                        pending_info.get("request_sha256") != request_sha or
                        pending_info.get("formal_release_sha256") != formal_release.get("sha256") or not response_path.is_file()):
                    raise RuntimeError("formal request has unknown delivery status; manual investigation required")
                saved = json.loads(response_path.read_text(encoding="utf-8"))
                if saved.get("status") not in {"response_received", "service_error", "pre_send_failure"}:
                    raise RuntimeError("formal response is incomplete; manual investigation required")
                # A durable response supersedes pending; malformed records still fail closed.
                request = json.loads((requests / f"{pending_name}.json").read_text(encoding="utf-8"))
                if request.get("sha256") != request_sha or digest(request.get("payload")) != request_sha:
                    raise ValueError("pending request does not match the frozen request")
                if saved.get("status") == "response_received":
                    process_formal_response(saved["raw_response"], group.rsplit("_", 1)[-1],
                        (saved.get("usage") or {}).get("stop_reason"), allowed_state_ids,
                        require_stop_reason=saved.get("backend") == "aws-bedrock-converse")
                pending.unlink()
                sync_directory()
            while True:
                prior = prepare_call(directory, name, formal_release, request_sha, allowed_state_ids)
                if prior is not None:
                    return prior["processed_response"], prior["backend"], prior["usage"], prior["duration_sec"]
                attempt = len(list(requests.glob(f"{group}_attempt*_response.json"))) + 1
                attempt_name = f"{group}_attempt{attempt}"
                target = requests / f"{attempt_name}_response.json"
                save_request(directory, attempt_name, config, prompt)
                with (requests / f"{attempt_name}.json").open("rb") as request_file:
                    os.fsync(request_file.fileno())
                with pending.open("x", encoding="utf-8") as stream:
                    json.dump({"request": attempt_name, "request_sha256": request_sha,
                               "formal_release_sha256": formal_release.get("sha256")}, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                sync_directory()
                token = _recorded_bedrock_call.set(True)
                try:
                    try:
                        text, backend, usage, duration = call(config, prompt)
                    finally:
                        _recorded_bedrock_call.reset(token)
                except BedrockRequestError as exc:
                    if exc.delivery == "unknown":
                        raise
                    payload = {"status": "pre_send_failure" if exc.delivery == "pre_send" else "service_error",
                               "delivery": exc.delivery, "code": exc.code, "http_status": exc.http_status,
                               "processing_status": "not_processed" if exc.delivery == "pre_send" or exc.retryable else "unknown",
                               "request_id": exc.request_id, "attempt": attempt,
                               "formal_release_sha256": formal_release.get("sha256"),
                               "retryable": exc.retryable, "error": str(exc), "usage": None}
                    persist_response(target, payload)
                    pending.unlink()
                    sync_directory()
                    if exc.retryable:
                        time.sleep(2 ** (attempt - 1))
                        continue
                    raise
                payload = {"status": "response_received", "raw_response": text,
                           "backend": backend, "usage": usage, "duration_sec": duration,
                           "attempt": attempt, "formal_release_sha256": formal_release.get("sha256")}
                import re
                match = re.match(r"run_?(\d+)", group)
                context = contract["payload"].get("context", {}) if contract else {}
                payload["generation_identity"] = {"model_id": getattr(config, "model_name", None),
                    "run": int(match.group(1)) if match else None,
                    "time_band": group.rsplit("_", 1)[-1],
                    "method": context.get("method") or ("llm_only" if context.get("time_mode") else "proposed"),
                    "generation_contract_sha256": contract.get("sha256") if contract else None}
                validation_error = None
                processed, operations = mechanical_format(text)
                payload["processed_response"] = processed
                payload["format_processing"] = {"operations": operations}
                try:
                    process_formal_response(text, group.rsplit("_", 1)[-1], (usage or {}).get("stop_reason"),
                                            allowed_state_ids, require_stop_reason=backend == "aws-bedrock-converse")
                except ValueError as exc:
                    validation_error = exc
                    payload["validation_error"] = str(exc)
                    message = str(exc)
                    stop_reason = (usage or {}).get("stop_reason")
                    if stop_reason == "max_tokens":
                        category = "output_limit"
                    elif stop_reason not in (None, "end_turn") or "stop reason" in message:
                        category = "provider_stop"
                    elif not processed:
                        category = "no_text"
                    elif "state IDs absent" in message:
                        category = "unknown_state_id"
                    elif isinstance(exc.__cause__, json.JSONDecodeError) or "duplicate JSON key" in message:
                        category = "invalid_json"
                    else:
                        category = "invalid_schema"
                    payload["failure_class"] = category
                payload["format_processing"]["status"] = "rejected" if validation_error else "accepted"
                persist_response(target, payload)
                pending.unlink()
                sync_directory()
                if validation_error is not None:
                    raise validation_error
                return processed, backend, usage, duration
    save_request(directory, name, config, prompt)
    path = Path(directory) / "requests" / f"{name}_response.json"
    index = 1
    target = path
    while target.exists():
        index += 1
        target = path.with_name(f"{path.stem}_call{index}.json")
    try:
        text, backend, usage, duration = call(config, prompt)
    except Exception as exc:
        payload = {"status": "transport_failure", "error": str(exc), "usage": None}
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        raise
    payload = {
        "status": "response_received",
        "raw_response": text,
        "backend": backend,
        "usage": usage,
        "duration_sec": duration,
    }
    # Repeated invocation is a new attempt even if its prompt is identical.
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if formal_release:
        process_formal_response(text, name.rsplit("_attempt", 1)[0].rsplit("_", 1)[-1])
    return text, backend, usage, duration
