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


def recorded_call(config, prompt, directory, name, call):
    """Preserve returned usage/raw response per application attempt, including failures."""
    from src.behavior_pattern_mining.generation_release import active_release
    from src.behavior_pattern_mining.llm.formal_generation import prepare_call, validate_response
    formal_release = active_release(config)
    if formal_release:
        requests = Path(directory) / "requests"
        requests.mkdir(parents=True, exist_ok=True)
        group = name.rsplit("_attempt", 1)[0]
        with (requests / f"{group}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            pending = requests / f"{group}.pending"
            if pending.exists():
                raise RuntimeError("formal request has unknown delivery status; manual investigation required")
            prior = prepare_call(directory, name, formal_release, digest(request_payload(config, prompt)))
            if prior is not None:
                return prior["raw_response"], prior["backend"], prior["usage"], prior["duration_sec"]
            target = requests / f"{name}_response.json"
            if target.exists():
                raise RuntimeError("formal attempt already recorded; use the next attempt identifier")
            save_request(directory, name, config, prompt)
            with pending.open("x", encoding="utf-8") as stream:
                json.dump({"request": name}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            directory_fd = os.open(requests, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
            text, backend, usage, duration = call(config, prompt)
            payload = {"status": "response_received", "raw_response": text,
                       "backend": backend, "usage": usage, "duration_sec": duration}
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=requests, delete=False) as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
                temporary = Path(stream.name)
            os.replace(temporary, target)
            directory_fd = os.open(requests, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
            pending.unlink()
            validate_response(text, group.rsplit("_", 1)[-1])
            return text, backend, usage, duration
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
        validate_response(text, name.rsplit("_attempt", 1)[0].rsplit("_", 1)[-1])
    return text, backend, usage, duration
