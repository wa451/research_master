import os
import subprocess
import sys
from pathlib import Path


def test_formal_worker_rejects_wrong_source_before_preparation(tmp_path: Path) -> None:
    worker = (
        Path(__file__).resolve().parents[1] / "src/smart_home_sim/experiments/research_worker.py"
    )
    env = os.environ.copy()
    env["BPM_GENERATION_RELEASE"] = str(tmp_path / "unused-release.json")
    env.pop("BPM_ALLOW_EXTERNAL_API", None)
    result = subprocess.run(
        [
            sys.executable,
            str(worker),
            "prepare",
            "--research-root",
            str(tmp_path),
            "--run",
            str(tmp_path / "run"),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "formal Hestia worker is outside the frozen research tree" in result.stderr
    assert not (tmp_path / "run").exists()
