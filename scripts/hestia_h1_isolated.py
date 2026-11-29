#!/usr/bin/env python3
"""Offline-only Hestia raw simulation using an explicitly pinned source snapshot."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "5411191e7fa2e5a795a4ed1118c046abbab3a3e2"
PLAN = "Hestia/examples/experiments/noise_free_duration.yaml"
SOURCE = "Hestia/src"
PACKAGES = (
    "pydantic",
    "pydantic-core",
    "simpy",
    "PyYAML",
    "networkx",
    "typing-extensions",
)


def offline() -> None:
    def audit(event, args):
        if event in {
            "socket.connect",
            "socket.getaddrinfo",
            "socket.bind",
            "socket.sendto",
        }:
            raise RuntimeError("external network is disabled")

    sys.addaudithook(audit)


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def blob(path: Path) -> str:
    data = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def source_manifest() -> dict[str, str]:
    rows = git("ls-tree", "-r", COMMIT, "--", SOURCE, PLAN).decode().splitlines()
    result = {}
    for row in rows:
        header, name = row.split("\t", 1)
        mode, kind, digest = header.split()
        if kind != "blob" or mode not in {"100644", "100755"}:
            raise ValueError(f"unsupported source entry: {name}")
        result[name] = digest
    if not result or PLAN not in result:
        raise ValueError("source commit is incomplete")
    return result


def verify_snapshot(snapshot: Path, expected: dict[str, str]) -> None:
    actual = {
        p.relative_to(snapshot).as_posix()
        for p in (snapshot / SOURCE).rglob("*")
        if p.is_file()
    }
    actual.add(PLAN)
    if actual != set(expected):
        raise ValueError("frozen source file list differs from pinned commit")
    for name, digest in expected.items():
        if blob(snapshot / name) != digest:
            raise ValueError(f"frozen source differs from pinned commit: {name}")


def versions() -> dict[str, str]:
    return {name: importlib.metadata.version(name) for name in PACKAGES}


def dependency_hashes(site: Path) -> dict[str, str]:
    return {
        p.relative_to(site).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(site.rglob("*"))
        if p.is_file()
    }


def run_worker(args: argparse.Namespace) -> None:
    offline()
    home = args.directory.resolve()
    config = json.loads((home / "environment.json").read_text())
    if (
        os.path.abspath(sys.executable) != config["python"]
        or sys.prefix != config["prefix"]
    ):
        raise ValueError("worker Python environment differs from pinned environment")
    expected = source_manifest()
    if expected != config["source_blobs"]:
        raise ValueError("source manifest differs from pinned commit")
    snapshot = home / "source"
    verify_snapshot(snapshot, expected)
    if (
        dependency_hashes(Path(config["dependency_site"]))
        != config["dependency_hashes"]
    ):
        raise ValueError("frozen dependency files have changed")
    sys.path.insert(0, config["dependency_site"])
    sys.path.insert(0, str(snapshot / SOURCE))
    import smart_home_sim

    location = Path(smart_home_sim.__file__).resolve()
    if not location.is_relative_to((snapshot / SOURCE).resolve()):
        raise ValueError(f"Hestia imported from wrong location: {location}")
    installed = versions()
    if installed != config["dependencies"]:
        raise ValueError("dependency versions differ from pinned environment")
    from smart_home_sim.experiments.artifacts import generate
    from smart_home_sim.experiments.plan import load_plan

    plan = load_plan(snapshot / PLAN)
    if args.mode in {"smoke", "first"}:
        plan = plan.model_copy(
            update={
                "conditions": [
                    next(c for c in plan.conditions if c.id == "compact_base")
                ],
                "seeds": [11],
            }
        )
    if args.mode == "smoke":
        plan = plan.model_copy(update={"train_days": 1, "test_days": 1})
    info = {
        "source_commit": COMMIT,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.executable,
        "prefix": sys.prefix,
        "sys_path": sys.path,
        "module": str(location),
        "dependencies": installed,
        "plan": plan.model_dump(mode="json"),
        "worker_script": str(Path(__file__).resolve()),
        "mode": args.mode,
    }
    destination = home / args.mode
    if destination.exists():
        raise FileExistsError(f"refusing to overwrite {destination}")
    info_path = home / f"{args.mode}_worker.json"
    with info_path.open("x", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    runs = generate(plan, destination)
    verify_snapshot(snapshot, expected)
    if (
        dependency_hashes(Path(config["dependency_site"]))
        != config["dependency_hashes"]
    ):
        raise ValueError("frozen dependency files changed during simulation")
    info["finished_at"] = datetime.now(timezone.utc).isoformat()
    info["run_count"] = len(runs)
    info["generated_markers"] = {
        str(p.relative_to(home)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(destination.rglob("generated.json"))
    }
    info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps({"mode": args.mode, "runs": len(runs), "module": str(location)}),
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "run", "worker"])
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--mode", choices=["smoke", "first", "full"], default="smoke")
    args = parser.parse_args()
    if args.action == "worker":
        run_worker(args)
        return
    offline()
    home = args.directory.resolve()
    python = home / "venv/bin/python"
    if args.action == "init":
        home.mkdir(parents=True, exist_ok=False)
        snapshot = home / "source"
        snapshot.mkdir()
        archive = git("archive", COMMIT, SOURCE, PLAN)
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
            tar.extractall(snapshot, filter="data")
        expected = source_manifest()
        verify_snapshot(snapshot, expected)
        subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", str(home / "venv")],
            check=True,
        )
        source_site = subprocess.check_output(
            [
                str(ROOT / "Hestia/.venv/bin/python"),
                "-I",
                "-c",
                "import site; print(site.getsitepackages()[0])",
            ],
            text=True,
        ).strip()
        site = str(home / "dependencies")
        shutil.copytree(
            source_site,
            site,
            ignore=shutil.ignore_patterns("*.pth", "__pycache__", "*.pyc"),
        )
        version_script = "import sys,importlib.metadata,json;sys.path.insert(0,sys.argv[1]);print(json.dumps({x:importlib.metadata.version(x) for x in sys.argv[2:]}))"
        deps = json.loads(
            subprocess.check_output(
                [str(python), "-I", "-c", version_script, site, *PACKAGES], text=True
            )
        )
        config = {
            "commit": COMMIT,
            "source_blobs": expected,
            "python": str(python),
            "prefix": str(home / "venv"),
            "dependency_site": site,
            "dependencies": deps,
            "dependency_hashes": dependency_hashes(Path(site)),
        }
        (home / "environment.json").write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n"
        )
        print(f"initialized {home} without network")
    else:
        env = {
            "PATH": os.defpath,
            "HOME": str(home),
            "AWS_EC2_METADATA_DISABLED": "true",
        }
        command = [
            str(python),
            "-I",
            "-B",
            str(Path(__file__).resolve()),
            "worker",
            "--directory",
            str(home),
            "--mode",
            args.mode,
        ]
        print("worker command: " + " ".join(command), flush=True)
        subprocess.run(command, env=env, check=True)


if __name__ == "__main__":
    main()
