"""Run an existing formal CLI and persist its exit independently of Streamlit."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from uuid import uuid4

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.batch_runner import read_json, timestamp, write_json


def launch_tracked(repo, command, *, cwd, env, log, lock, descriptors, evaluations, title,
                   target=None, workers=None, stop=None):
    path = repo / "output/dashboard_activity" / f"{uuid4().hex}.json"
    log_start = log.stat().st_size if log.is_file() else 0
    record = {
        "evaluations": list(evaluations), "title": title, "log": str(log), "log_start": log_start,
        "lock": str(lock), "target": str(target) if target else None,
        "workers": workers, "stop": str(stop) if stop else None,
        "started_at": timestamp(), "status": "running",
    }
    write_json(path, record)
    try:
        with log.open("a", encoding="utf-8") as stream:
            return subprocess.Popen(
                [sys.executable, "-I", "-B", str(Path(__file__).resolve()), str(path),
                 ",".join(map(str, descriptors)), *command],
                cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, pass_fds=descriptors, start_new_session=True,
            )
    except OSError:
        write_json(path, {**record, "status": "failed", "finished_at": timestamp()})
        raise


def run(path, descriptors, command):
    record = read_json(path)
    if record is None:
        raise ValueError("実行記録を読み取れません。")
    try:
        code = subprocess.run(command, pass_fds=descriptors, check=False).returncode
    except OSError:
        write_json(path, {**record, "status": "failed", "finished_at": timestamp()})
        raise
    stop = record.get("stop")
    # Generation can exit cleanly after a stop request. The monitor consults
    # the generation ledger as well before presenting the outcome.
    cancelled = False
    if stop and Path(stop).is_file():
        cancelled = code == 0
        if not cancelled:
            # Existing downstream CLIs report a deliberate stop as a nonzero
            # exit. Inspect this attempt's log, excluding previous attempts.
            log = Path(record["log"])
            with log.open("rb") as stream:
                stream.seek(max(record["log_start"], log.stat().st_size - 12_000))
                cancelled = b"stop requested before the next send" in stream.read()
    status = "cancelled" if cancelled else "succeeded" if code == 0 else "failed"
    write_json(path, {**record, "status": status, "returncode": code, "finished_at": timestamp()})
    return code


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1]), tuple(int(fd) for fd in sys.argv[2].split(",") if fd), sys.argv[3:]))
