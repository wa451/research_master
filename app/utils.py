"""Utilities for command execution, logs, and result discovery."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import time
from typing import Callable, Iterable, Mapping
from uuid import uuid4

from app.command_builder import PROJECT_ROOT, command_preview, display_path
from experiment_config import current_model_output_root, current_model_results_root


SECRET_RE = re.compile(r"(?i)(api[_-]?key|token|secret|password)(=|:)\s*([^\s]+)")


@dataclass
class CommandResult:
    returncode: int
    elapsed_seconds: float
    log_path: Path
    output: str


def now_stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def safe_run_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", name.strip())
    return cleaned.strip("_") or "run"


def redact_text(text: str) -> str:
    redacted = SECRET_RE.sub(r"\1\2 [REDACTED]", text)
    for key, value in os.environ.items():
        if not value or len(value) < 8:
            continue
        upper = key.upper()
        if any(marker in upper for marker in ["API_KEY", "TOKEN", "SECRET", "PASSWORD"]):
            redacted = redacted.replace(value, "[REDACTED]")
    return redacted


def ensure_log_dir(base_dir: Path, evaluation: str, run_name: str) -> Path:
    log_dir = base_dir / safe_run_name(evaluation) / f"{now_stamp()}_{safe_run_name(run_name)}_{uuid4().hex[:8]}"
    log_dir.mkdir(parents=True, exist_ok=False)
    return log_dir


def append_history(log_root: Path, record: dict) -> None:
    log_root.mkdir(parents=True, exist_ok=True)
    history_path = log_root / "command_history.jsonl"
    with history_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_command(
    command: list[str],
    *,
    cwd: Path = PROJECT_ROOT,
    log_path: Path,
    on_output: Callable[[str], None] | None = None,
    environment_overrides: Mapping[str, str] | None = None,
) -> CommandResult:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    if environment_overrides:
        env.update(environment_overrides)
    if os.environ.get("BPM_EVALUATION7_OFFLINE") == "1":
        env["BPM_ALLOW_EXTERNAL_API"] = "0"
    output_parts: list[str] = []
    with log_path.open("w", encoding="utf-8") as log_file:
        override_preview = " ".join(
            f"{key}={value}" for key, value in sorted((environment_overrides or {}).items())
        )
        header = f"$ {command_preview(command)}\n"
        if override_preview:
            header += f"# subprocess environment: {override_preview}\n"
        header += "\n"
        log_file.write(header)
        try:
            process = subprocess.Popen(
                command,
                cwd=str(cwd),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env=env,
            )
        except FileNotFoundError as exc:
            executable = command[0] if command else "<empty command>"
            message = (
                f"実行コマンドが見つかりません: {executable}\n"
                "ダッシュボードを .app または start_dashboard.command から再起動するか、"
                "サイドバーの「Python実行方法」を利用可能な環境に変更してください。\n"
                f"詳細: {exc}\n"
            )
            log_file.write(message)
            return CommandResult(
                returncode=127,
                elapsed_seconds=time.monotonic() - started,
                log_path=log_path,
                output=message,
            )
        assert process.stdout is not None
        with process.stdout:
            for raw_line in process.stdout:
                line = redact_text(raw_line)
                output_parts.append(line)
                log_file.write(line)
                log_file.flush()
                if on_output is not None:
                    on_output("".join(output_parts))
        returncode = process.wait()
    elapsed = time.monotonic() - started
    return CommandResult(
        returncode=returncode,
        elapsed_seconds=elapsed,
        log_path=log_path,
        output="".join(output_parts),
    )


def file_status_rows(paths: Iterable[Path]) -> list[dict[str, str]]:
    rows = []
    for path in paths:
        exists = path.exists()
        rows.append(
            {
                "path": display_path(path),
                "status": "exists" if exists else "missing",
                "size": str(path.stat().st_size) if exists and path.is_file() else "",
            }
        )
    return rows


def discover_result_files(base_dirs: Iterable[Path]) -> list[Path]:
    files: list[Path] = []
    for base_dir in base_dirs:
        if not base_dir.exists():
            continue
        for pattern in ("*.csv", "*.json", "*.png", "*.svg"):
            files.extend(base_dir.rglob(pattern))
    return sorted(set(files))


def discover_result_dirs() -> list[Path]:
    model_root = current_model_results_root()
    model_output = current_model_output_root()
    candidates = [
        model_root / "9_hestia",
        model_root / "5_pattern_quality_fixed",
        model_root / "6_adl_match",
        model_root / "7_param_search_14d_5runs",
        model_root / "api_smoke_tests",
        model_root / "8_vs_llm_own_id_fixed",
        model_root / "8_proposed_own_id_fixed",
        model_root / "10_switchbot",
        PROJECT_ROOT / "results" / "9_hestia",
        PROJECT_ROOT / "results" / "4_adl_detect",
        PROJECT_ROOT / "results" / "5_pattern_quality",
        PROJECT_ROOT / "results" / "5_pattern_quality_fixed",
        PROJECT_ROOT / "results" / "6_adl_match",
        PROJECT_ROOT / "results" / "7_param_search",
        PROJECT_ROOT / "results" / "api_smoke_tests",
        PROJECT_ROOT / "results" / "8_vs_llm_own_id_fixed",
        PROJECT_ROOT / "results" / "8_proposed_own_id_fixed",
        model_output / "6_adl_evaluation_14",
        model_output / "6_adl_evaluation_15_1_14days",
        model_output / "6_adl_evaluation_30",
        model_output / "6_adl_evaluation_30_1_30days",
    ]
    dirs: set[Path] = set()
    for candidate in candidates:
        if candidate.exists():
            dirs.add(candidate)
            for child in candidate.rglob("*"):
                if child.is_dir() and (any(child.glob("*.csv")) or any(child.glob("*.json")) or any(child.glob("*.png"))):
                    dirs.add(child)
    return sorted(dirs)


def load_history(log_root: Path, limit: int = 200) -> list[dict]:
    history_path = log_root / "command_history.jsonl"
    if not history_path.exists():
        return []
    lines = history_path.read_text(encoding="utf-8").splitlines()
    records = []
    for line in lines[-limit:]:
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def metric_columns(columns: Iterable[str]) -> list[str]:
    preferred = [
        "useful_non_redundant_pattern_rate",
        "fragmentation_rate",
        "contextless_useless_rate",
        "mean_multilabel_f1",
        "multilabel_f1",
        "f1",
        "macro_f1",
        "micro_f1",
        "mean_exact_set_match",
        "mean_accuracy",
        "mean_jaccard",
        "precision",
        "recall",
        "accuracy",
    ]
    available = list(columns)
    matched = [name for name in preferred if name in available]
    matched.extend([name for name in available if name not in matched and any(token in name.lower() for token in ["f1", "precision", "recall", "accuracy", "jaccard"])])
    return matched
