"""Offline freeze/check for one preregistered regeneration protocol. No LLM imports."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
RELEASE_ENV = "BPM_GENERATION_RELEASE"
DEPENDENCIES = ("pandas", "numpy", "networkx", "scipy", "matplotlib", "boto3",
                "botocore", "google-genai", "python-dotenv", "hestia-cleanroom-sim")
SOURCE_ROOTS = ("src", "scripts", "tests", "configs", "prompts", "Hestia/src", "Hestia/tests",
                "Hestia/scenarios", "Hestia/examples/experiments")
SOURCE_FILES = ("experiment_config.py", "pyproject.toml", "uv.lock", "Hestia/pyproject.toml", "Hestia/uv.lock")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))



def atomic_write_text(path, content):
    """Publish a complete checkpoint or status, retaining the prior file on interruption."""
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def source_paths(root, *, scope=None):
    """Include executable sources, public settings/prompts and locked dependencies only."""
    root = Path(root)
    found = set()
    roots, files = SOURCE_ROOTS, SOURCE_FILES
    if scope in {"evaluation7_generation", "downstream_generation"}:
        roots = tuple(folder for folder in roots if not folder.startswith("Hestia/")) + ("app",)
        files = tuple(name for name in files if not name.startswith("Hestia/")) + (
            "master-research-dashboard.app/Contents/MacOS/master-research-dashboard",
        )
    for folder in roots:
        for path in (root / folder).rglob("*"):
            if path.is_file() and path.suffix in {".py", ".json", ".yaml", ".yml", ".md"}:
                if "__pycache__" not in path.parts:
                    found.add(path.relative_to(root).as_posix())
    for name in files:
        if (root / name).is_file():
            found.add(name)
    return sorted(found)


def environment():
    versions = {}
    for name in DEPENDENCIES:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return {"python": platform.python_version(), "implementation": platform.python_implementation(),
            "platform": sys.platform, "packages": versions}


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def freeze(root, protocol_path, destination):
    root = Path(root).resolve()
    protocol_path = Path(protocol_path).resolve()
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(f"release already exists; check it or use a new release: {destination}")
    relative_protocol = protocol_path.relative_to(root).as_posix()
    protocol = read_json(protocol_path)
    scope = protocol.get("release_scope")
    paths = source_paths(root, scope=scope)
    if relative_protocol not in paths:
        raise ValueError("protocol must be a public tracked config or source file")
    tracked = set(git(root, "ls-files").splitlines())
    untracked = sorted(set(paths) - tracked)
    if untracked:
        raise ValueError(f"commit source files before freeze: {untracked}")
    # Include deleted tracked inputs as well as the files currently present.
    if subprocess.run(["git", "-C", str(root), "diff", "--quiet", "HEAD", "--",
                       *SOURCE_ROOTS, *SOURCE_FILES]).returncode:
        raise ValueError("generation/evaluation code or settings are uncommitted; freeze refused")
    head = git(root, "rev-parse", "HEAD")
    result = snapshot_manifest(root, relative_protocol, head)
    check = {name: sha256(root / name) for name in source_paths(root, scope=scope)}
    if check != result["payload"]["files"] or git(root, "rev-parse", "HEAD") != head:
        raise ValueError("source changed during freeze; retry after work settles")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return result


def snapshot_manifest(root, relative_protocol, commit):
    """Record a source tree already materialized from one Git commit."""
    root = Path(root)
    protocol = read_json(root / relative_protocol)
    paths = source_paths(root, scope=protocol.get("release_scope"))
    if relative_protocol not in paths:
        raise ValueError("protocol is outside the frozen source")
    payload = {"schema_version": 1, "source_commit": commit, "protocol_path": relative_protocol,
               "protocol": protocol, "files": {name: sha256(root / name) for name in paths},
               "environment": environment()}
    return {"sha256": digest(payload), "payload": payload}


def check_release(path, root=ROOT):
    record = read_json(path)
    payload = record["payload"]
    if record.get("sha256") != digest(payload):
        raise ValueError("release manifest checksum mismatch")
    scope = payload["protocol"].get("release_scope")
    current = {name: sha256(Path(root) / name) for name in source_paths(root, scope=scope)}
    if current != payload["files"]:
        raise ValueError("code/settings/prompts changed after freeze; create a new release")
    if read_json(Path(root) / payload["protocol_path"]) != payload["protocol"]:
        raise ValueError("protocol changed after freeze")
    if environment() != payload["environment"]:
        raise ValueError("Python or installed dependency versions differ from frozen environment")
    return record


def active_release(config=None):
    path = os.environ.get(RELEASE_ENV)
    if not path:
        return None
    record = check_release(path)
    protocol = record["payload"]["protocol"]
    if config is not None:
        if config.model_name not in protocol["models"]:
            raise ValueError("runtime model is outside the formal protocol")
        for key, expected in protocol["runtime"].items():
            if getattr(config, key, None) != expected:
                raise ValueError(f"formal runtime mismatch: {key}")
        from src.behavior_pattern_mining.llm.client import bedrock_runtime_client_config
        transport = bedrock_runtime_client_config()
        actual = {"read_timeout": transport.read_timeout, "connect_timeout": transport.connect_timeout,
                  "retry_mode": transport.retries["mode"],
                  "total_max_attempts": transport.retries["total_max_attempts"]}
        if actual != protocol["transport"]:
            raise ValueError("transport configuration differs from formal protocol")
    return record


def selection_release(release):
    """Resolve a frozen Evaluation 7 parent for a downstream release."""
    protocol = release["payload"]["protocol"]
    parent_digest = protocol.get("selection_parent_sha256")
    if parent_digest is None:
        return release
    if protocol.get("release_scope") != "downstream_generation":
        raise ValueError("selection parent is only valid for a downstream release")
    parent_path = os.environ.get("BPM_SELECTION_RELEASE")
    if not parent_path:
        raise ValueError("BPM_SELECTION_RELEASE is required for the selected Evaluation 7 parent")
    parent_path = Path(parent_path).resolve()
    parent = check_release(parent_path, parent_path.parent / "source")
    if parent["sha256"] != parent_digest:
        raise ValueError("Evaluation 7 parent release checksum mismatch")
    parent_protocol = parent["payload"]["protocol"]
    if parent_protocol.get("release_scope") != "evaluation7_generation":
        raise ValueError("selection parent is not an Evaluation 7 generation release")
    if parent_protocol.get("models") != ["us.openai.gpt-6.2-sol"]:
        raise ValueError("downstream selection parent must be the formal GPT-6.2 Sol Evaluation 7 release")
    models = protocol.get("models", [])
    if len(models) != 1 or models[0] not in {"us.openai.gpt-6.2-sol", "us.anthropic.claude-opus-5-5"}:
        raise ValueError("downstream generation model is unsupported")
    authority = protocol.get("selection_authority", {})
    if (authority.get("model", "us.openai.gpt-6.2-sol") != "us.openai.gpt-6.2-sol"
            or models[0] == "us.anthropic.claude-opus-5-5"
            and authority.get("opus_results_may_select_downstream_condition") is not False):
        raise ValueError("downstream K/h authority must remain GPT-6.2 Sol")
    for key in ("runtime", "transport", "run_ids", "time_bands", "aruba"):
        if protocol.get(key) != parent_protocol.get(key):
            raise ValueError(f"downstream and selection release conditions differ: {key}")
    return parent


def validate_run_grid(actual, expected_runs, bands):
    """No method-specific missing-run exclusion in a formal comparison."""
    expected = {(int(run), band) for run in expected_runs for band in bands}
    for method, rows in actual.items():
        cells = {}
        for row in rows:
            cell = (int(row["run"]), row["time_band"])
            if cell in cells:
                raise ValueError(f"duplicate formal completion cell: {method} {cell}")
            cells[cell] = row["status"]
        if set(cells) != expected or any(v not in {"success", "empty_prediction"} for v in cells.values()):
            raise ValueError(f"incomplete/invalid formal generation grid: {method}")
    if not actual:
        raise ValueError("no methods supplied for formal completion validation")
    return {method: len(expected) for method in actual}
