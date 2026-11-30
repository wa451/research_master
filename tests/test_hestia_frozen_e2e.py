"""Real frozen Hestia worker and mock transport; requires locally prepared H-1 raw."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
H1 = ROOT / "output/hestia_h1_frozen_5411191_20261129"


@pytest.mark.skipif(
    not (H1 / "provenance.json").is_file(), reason="local H-1 raw inputs unavailable"
)
def test_frozen_worker_continuation_and_recovery(tmp_path: Path):
    checkout = tmp_path / "checkout"
    revision = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
    ).strip()
    subprocess.run(
        [
            "git",
            "clone",
            "--quiet",
            "--shared",
            "--no-checkout",
            str(ROOT),
            str(checkout),
        ],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(checkout), "checkout", "--quiet", "--detach", revision],
        check=True,
    )
    source_venv = ROOT / ".venv"
    if sys.platform == "darwin":
        subprocess.run(
            ["cp", "-cR", str(source_venv), str(checkout / ".venv")], check=True
        )
    else:
        shutil.copytree(source_venv, checkout / ".venv", symlinks=True)
    site = checkout / ".venv/lib/python3.12/site-packages"
    for editable in site.glob("*.pth"):
        editable.unlink()
    (site / "sitecustomize.py").write_text(
        """import os, socket\ndef deny(*a, **k): raise RuntimeError("network disabled")\nsocket.socket.connect = socket.socket.connect_ex = socket.socket.sendto = deny\nsocket.getaddrinfo = deny\nif os.environ.get("HESTIA_TEST_MOCK_LOG"):\n    from src.behavior_pattern_mining.llm import pattern_extractor\n    def fake(config, prompt):\n        path = os.environ["HESTIA_TEST_MOCK_LOG"]\n        try:\n            with open(path, encoding="utf-8") as f: count = sum(1 for _ in f)\n        except FileNotFoundError: count = 0\n        with open(path, "a", encoding="utf-8") as f: f.write(config.model_name + "\\n")\n        return ("{" if count == 0 else "[]"), "mock", {"prompt_tokens":1,"response_tokens":1,"total_tokens":2}, 0.01\n    pattern_extractor.call_llm = fake\n"""
    )
    python = checkout / ".venv/bin/python"
    release = tmp_path / "release.json"
    run = tmp_path / "run"
    env = os.environ.copy()
    for name in (
        "BPM_ALLOW_EXTERNAL_API",
        "BPM_GENERATION_RELEASE",
        "HESTIA_TEST_MOCK_LOG",
    ):
        env.pop(name, None)
    env.update(
        PYTHONPATH=f"{checkout}:{checkout}/Hestia/src",
        AWS_EC2_METADATA_DISABLED="true",
        PYTHONDONTWRITEBYTECODE="1",
        MPLBACKEND="Agg",
    )
    subprocess.run(
        [
            str(python),
            "scripts/freeze_generation_release.py",
            "freeze",
            "--manifest",
            str(release),
            "--protocol",
            str(checkout / "configs/hestia_candidate_20261130_v2.json"),
        ],
        cwd=checkout,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    env["BPM_GENERATION_RELEASE"] = str(release)
    prepare = """from pathlib import Path\nfrom src.behavior_pattern_mining.generation_release import active_release\nfrom smart_home_sim.experiments.h1_source import materialize_h1_window\nfrom smart_home_sim.experiments.research import prepare, verify_prepared\nimport sys\nroot=Path.cwd();run=Path(sys.argv[2]);materialize_h1_window(Path(sys.argv[1]),"compact_base",11,3,run,active_release());prepare(run,root);verify_prepared(run)\n"""
    subprocess.run(
        [str(python), "-c", prepare, str(H1), str(run)],
        cwd=checkout,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    exercise = """from pathlib import Path\nimport json,sys\nfrom smart_home_sim.experiments.research import extract,FormalGenerationIncomplete\nrun=Path(sys.argv[1]);out=Path(sys.argv[2]);model=sys.argv[3];log=Path(sys.argv[4])\ndef execute():\n try: extract(run,Path.cwd(),out,model)\n except FormalGenerationIncomplete: pass\n else: raise AssertionError("expected incomplete result")\nexecute();assert len(log.read_text().splitlines())==20\nc=json.loads((out/"predictions/llm/generation_contract.json").read_text());assert Path(c["payload"]["context"]["input_preparation"])==(run/"prepared.json").resolve()\np=out/"predictions/llm/llm_mode_records_run2";raw=p/"state_transition_Morning_raw.txt";metrics=p/"state_transition_Morning_metrics.json";original=metrics.read_bytes();raw.unlink();metrics.unlink()\nexecute();assert len(log.read_text().splitlines())==20 and raw.read_text()=="[]" and metrics.read_bytes()==original\n"""
    for model in ("us.openai.gpt-6.2-sol", "us.anthropic.claude-fable-5"):
        log = tmp_path / f"{model}.log"
        output = tmp_path / "hestia_candidate_20261130_v2" / model
        child_env = {
            **env,
            "LLM_PROVIDER": "bedrock",
            "AWS_REGION": "us-east-2",
            "BEDROCK_MODEL_ID": model,
            "HESTIA_TEST_MOCK_LOG": str(log),
        }
        subprocess.run(
            [str(python), "-c", exercise, str(run), str(output), model, str(log)],
            cwd=checkout,
            env=child_env,
            check=True,
            capture_output=True,
            text=True,
        )
