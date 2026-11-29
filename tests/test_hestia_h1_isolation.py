"""Offline integration tests for the isolated Hestia simulation worker."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/hestia_h1_isolated.py"


class IsolatedWorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = (Path(self.temp.name) / "isolated").resolve()
        self.run_command("init")

    def run_command(self, action, *extra, expected=0, env=None):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                action,
                "--directory",
                str(self.home),
                *extra,
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if expected == 0:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_real_worker_ignores_original_pythonpath(self):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "Hestia/src")
        self.run_command("run", "--mode", "smoke", env=env)
        record = json.loads((self.home / "smoke_worker.json").read_text())
        self.assertTrue(
            Path(record["module"]).is_relative_to(self.home / "source/Hestia/src")
        )
        self.assertEqual(record["run_count"], 1)
        self.assertEqual(record["python"], str(self.home / "venv/bin/python"))
        self.assertTrue(list((self.home / "smoke").rglob("generated.json")))

    def test_changed_frozen_code_stops_before_simulation(self):
        target = self.home / "source/Hestia/src/smart_home_sim/engine.py"
        target.write_bytes(target.read_bytes() + b"\n# changed\n")
        result = self.run_command("run", "--mode", "smoke", expected=1)
        self.assertIn("frozen source differs", result.stderr)
        self.assertFalse((self.home / "smoke").exists())

    def test_changed_commit_manifest_stops_before_simulation(self):
        path = self.home / "environment.json"
        data = json.loads(path.read_text())
        data["source_blobs"]["Hestia/src/smart_home_sim/engine.py"] = "0" * 40
        path.write_text(json.dumps(data))
        result = self.run_command("run", "--mode", "smoke", expected=1)
        self.assertIn("source manifest differs", result.stderr)
        self.assertFalse((self.home / "smoke").exists())

    def test_wrong_worker_python_stops_before_simulation(self):
        result = self.run_command("worker", "--mode", "smoke", expected=1)
        self.assertIn("worker Python environment differs", result.stderr)
        self.assertFalse((self.home / "smoke").exists())

    def test_changed_dependency_version_stops_before_simulation(self):
        path = self.home / "environment.json"
        data = json.loads(path.read_text())
        data["dependencies"]["simpy"] = "0.0-invalid"
        path.write_text(json.dumps(data))
        result = self.run_command("run", "--mode", "smoke", expected=1)
        self.assertIn("dependency versions differ", result.stderr)
        self.assertFalse((self.home / "smoke").exists())


if __name__ == "__main__":
    unittest.main()
