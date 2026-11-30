#!/usr/bin/env python3
"""Prepare release-bound Hestia windows from verified H-1 raw, with no LLM calls."""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import fcntl
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "Hestia/src"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--h1-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.workers <= 4:
        parser.error("--workers must be between 1 and 4")
    if os.environ.get("BPM_ALLOW_EXTERNAL_API"):
        raise ValueError("offline preparation refuses the API permission setting")
    from smart_home_sim.experiments.artifacts import read_json
    from smart_home_sim.experiments.duration import _window_payload
    from smart_home_sim.experiments.h1_source import analysis_plan_from_h1, materialize_h1_window
    from smart_home_sim.experiments.plan import ExperimentPlan
    from smart_home_sim.experiments.research import prepare, verify_prepared

    from src.behavior_pattern_mining.generation_release import active_release, sha256

    release = active_release()
    if not release:
        raise ValueError("offline preparation requires a verified release")
    policy = release["payload"]["protocol"]["hestia"]
    h1 = args.h1_root.resolve()
    output = args.output.resolve()
    namespace = release["payload"]["protocol"]["protocol_id"]
    if namespace not in output.parts:
        raise ValueError("output must include the release namespace")
    binding = policy.get("h1_raw", {})
    if sha256(h1 / "provenance.json") != binding.get("provenance_sha256") or sha256(
        h1 / "full_worker.json"
    ) != binding.get("worker_sha256"):
        raise ValueError("H-1 records differ from release")
    plan = analysis_plan_from_h1(ExperimentPlan.model_validate(read_json(h1 / "full_worker.json")["plan"]), release)
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".preparation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        status_path = output / "preparation_status.json"
        identity = {"release": release["sha256"], "h1_root": str(h1), "expected": 72}
        if status_path.exists():
            status = read_json(status_path)
            if any(status.get(k) != v for k, v in identity.items()):
                raise ValueError(
                    "preparation directory belongs to another release or input"
                )
        elif any(p.name != ".preparation.lock" for p in output.iterdir()):
            raise ValueError("preparation directory is not empty")
        status = {**identity, "completed": [], "complete": False}

        def save() -> None:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=output, delete=False
            ) as f:
                json.dump(status, f, ensure_ascii=False, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
                temporary = f.name
            os.replace(temporary, status_path)

        save()
        jobs = []
        for days in policy["train_days"]:
            window_root = output / "windows" / f"train_{days}d"
            window_root.mkdir(parents=True, exist_ok=True)
            snapshot = window_root / "experiment.json"
            expected_plan = _window_payload(plan, days).model_dump(mode="json")
            if snapshot.exists():
                if read_json(snapshot) != expected_plan:
                    raise ValueError("existing window plan mismatch")
            else:
                with snapshot.open("x", encoding="utf-8") as stream:
                    json.dump(expected_plan, stream, ensure_ascii=False, indent=2)
                    stream.write("\n")
                    stream.flush()
                    os.fsync(stream.fileno())
            for condition in plan.conditions:
                for seed in plan.seeds:
                    relative = (
                        Path("windows")
                        / f"train_{days}d"
                        / "runs"
                        / condition.id
                        / f"seed_{seed}"
                    )
                    jobs.append((condition.id, seed, days, relative))

        def prepare_one(job):
            condition_id, seed, days, relative = job
            run = output / relative
            materialize_h1_window(h1, condition_id, seed, days, run, release)
            prepare(run, ROOT)
            verify_prepared(run)
            return relative

        remaining = iter(jobs)
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            active = set()
            while True:
                while len(active) < args.workers:
                    job = next(remaining, None)
                    if job is None:
                        break
                    active.add(executor.submit(prepare_one, job))
                if not active:
                    break
                done, active = wait(active, return_when=FIRST_COMPLETED)
                for future in done:
                    relative = future.result()
                    status["completed"].append(str(relative))
                    save()
                    print(f"prepared {len(status['completed'])}/72: {relative}", flush=True)
        if len(status["completed"]) != 72 or len(set(status["completed"])) != 72:
            raise ValueError("Hestia preparation grid is incomplete")
        status["complete"] = True
        save()


if __name__ == "__main__":
    main()
