"""Fail-closed generation contracts. Never infer provenance for old outputs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]


def digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def generation_contract(config, prompts, context=None):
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
    return {"sha256": digest(payload), "payload": payload}


def ensure_generation_contract(
    directory, contract, existing_outputs=(), *, read_only=False
):
    """Validate before metadata/output writes; unknown or changed inputs stop reuse."""
    path = Path(directory) / "generation_contract.json"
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


def save_request(directory, name, config, prompt):
    """Store the actual application request (including retry prompt), without credentials."""
    path = Path(directory) / "requests" / f"{name}.json"
    payload = {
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
    return text, backend, usage, duration
