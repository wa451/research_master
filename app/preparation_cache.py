"""Verified reuse for deterministic state-network and state-series preparation."""
from __future__ import annotations

import fcntl
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import tempfile
from contextlib import contextmanager


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_reusable_preparation(command: list[str]) -> bool:
    return ("scripts/run_build_network_from_labeled_casas.py" in command
            or ("scripts/evaluate_adl_labels.py" in command and "--state-series-only" in command))


def _fingerprint(step: dict, root: Path) -> tuple[dict, list[Path]]:
    command = step["command"]
    if not is_reusable_preparation(command):
        raise ValueError("unsupported preparation command")
    is_network = "scripts/run_build_network_from_labeled_casas.py" in command
    script = "scripts/run_build_network_from_labeled_casas.py" if is_network else "scripts/evaluate_adl_labels.py"
    script_index = command.index(script)
    expected_python = root / ".venv" / "bin" / "python"
    if command[:script_index] not in [[str(expected_python)], [".venv/bin/python"]]:
        raise ValueError("検証付き再利用にはPython実行方法として .venv/bin/python を選択してください")
    if Path(sys.prefix).resolve() != (root / ".venv").resolve():
        raise ValueError("ダッシュボードと準備処理で同じ .venv が必要です")
    options = command[script_index + 1:]
    if not is_network:
        if options.count("--state-series-only") != 1:
            raise ValueError("state-series-only の指定が不正です")
        options = [value for value in options if value != "--state-series-only"]
    allowed = ({"--labeled-casas", "--sensor-map", "--sensor-representation", "--days",
                "--n-states", "--hamming-threshold", "--smoothing-window-sec"} if is_network else
               {"--labeled-casas", "--state-table", "--sensor-map", "--sensor-representation",
                "--output-dir", "--write-state-series", "--hamming-threshold",
                "--state-series-preprocessing", "--smoothing-window-sec"})
    if len(options) % 2 or len(options) != 2 * len(allowed):
        raise ValueError("入力・条件をすべて明示した前処理だけ再利用できます")
    pairs = list(zip(options[::2], options[1::2]))
    if {key for key, _ in pairs} != allowed:
        raise ValueError("前処理引数が再利用対象と一致しません")
    values = dict(pairs)
    if not is_network and values["--state-series-preprocessing"] != "network-equivalent":
        raise ValueError("対応していない状態系列の前処理です")
    inputs = [Path(values["--labeled-casas"]), Path(values["--sensor-map"])]
    if not is_network:
        inputs.append(Path(values["--state-table"]))
    inputs = [(path if path.is_absolute() else root / path).resolve() for path in inputs]
    if any(not path.is_file() for path in inputs):
        raise ValueError("前処理の入力ファイルが見つかりません")
    outputs = [Path(path) for path in step["expected_outputs"]]
    outputs = [(path if path.is_absolute() else root / path).resolve() for path in outputs]
    if is_network:
        all_network = next((path for path in outputs if path.name == "state_transition_all.json"), None)
        if all_network is None or len(outputs) != 2:
            raise ValueError("前処理の出力先を特定できません")
        for band in ("Morning", "Daytime", "Night", "Midnight"):
            outputs.extend([all_network.with_name(f"state_transition_{band}.json"),
                            all_network.with_name(f"state_transition_{band}.png")])
    elif len(outputs) != 1 or outputs[0] != (root / values["--write-state-series"]).resolve():
        raise ValueError("状態系列の出力先が一致しません")
    source_files = list((root / "src").rglob("*.py"))
    source_files += [root / script, root / "app/preparation_cache.py", root / "experiment_config.py",
                     root / "pyproject.toml", root / "uv.lock", root / ".venv/pyvenv.cfg"]
    source_files += [path for path in (root / "configs").rglob("*")
                     if path.is_file() and path.suffix in {".yaml", ".yml", ".json"}]
    if any(not path.is_file() for path in source_files):
        raise ValueError("前処理コードまたは環境情報が不足しています")
    packages = {}
    for name in ("numpy", "pandas", "networkx", "matplotlib", "scipy", "PyYAML"):
        packages[name] = importlib.metadata.version(name)
    payload = {"command": command, "inputs": {str(path): _hash(path) for path in inputs},
               "sources": {str(path.relative_to(root)): _hash(path) for path in sorted(source_files)},
               "python": sys.version, "prefix": str(Path(sys.prefix).resolve()), "packages": packages,
               "environment": {name: os.environ.get(name) for name in
                   ("PYTHONPATH", "PYTHONHOME", "PYTHONHASHSEED", "PYTHONUTF8", "TZ", "LC_ALL", "LANG")},
               "outputs": [str(path) for path in outputs]}
    return payload, outputs


@contextmanager
def locked_preparation_cache(step: dict, root: Path):
    """Lock a shared output set until verification or generation has finished."""
    cache_dir = root / "output" / ".evaluation_dashboard_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    outputs = sorted(str((root / path).resolve()) for path in step["expected_outputs"])
    identity = hashlib.sha256(json.dumps(outputs).encode()).hexdigest()
    with (cache_dir / f"{identity}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield cache_dir / f"{identity}.json"


def check_preparation_cache(step: dict, root: Path, record_path: Path) -> tuple[str, dict]:
    fingerprint, outputs = _fingerprint(step, root)
    exists = [path.is_file() for path in outputs]
    if not any(exists):
        return "missing", fingerprint
    if not record_path.is_file():
        raise ValueError("既存前処理には検証記録がありません。既存ファイルを保護するため停止します")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    if record.get("fingerprint") != fingerprint:
        raise ValueError("前処理の入力・条件・コード・環境または出力が変化しました。既存ファイルを保護するため停止します")
    if record.get("status") == "in_progress":
        return "missing", fingerprint
    if not all(exists) or record.get("status") != "complete" or record.get("outputs") != {str(path): _hash(path) for path in outputs}:
        raise ValueError("前処理の出力が欠落または変化しました。既存ファイルを保護するため停止します")
    return "reused", fingerprint


def mark_preparation_started(record_path: Path, fingerprint: dict) -> None:
    _write_record(record_path, {"status": "in_progress", "fingerprint": fingerprint})


def save_preparation_cache(step: dict, root: Path, record_path: Path, before: dict) -> None:
    after, outputs = _fingerprint(step, root)
    if after != before or not all(path.is_file() for path in outputs):
        raise ValueError("前処理中に入力・コード・環境が変化したか出力が不足しました")
    record = {"status": "complete", "fingerprint": after, "outputs": {str(path): _hash(path) for path in outputs}}
    _write_record(record_path, record)


def _write_record(record_path: Path, record: dict) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=record_path.parent, delete=False) as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
        temporary = Path(stream.name)
    os.replace(temporary, record_path)
