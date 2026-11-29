"""Guard the formal scoring launch and input path construction."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.evaluation7_formal import launch_scoring
from scripts.run_evaluation7_formal_scoring import command, environment, link_checked


class FormalScoringWebTests(unittest.TestCase):
    def test_command_binds_formal_grid_and_frozen_script(self):
        directory = Path("/tmp/fixture-release")
        release = {"payload": {"protocol": {"protocol_id": "evaluation7_gpt62_sol_v1"}}}
        args = command(directory, release, Path("/tmp/results"), Path("/tmp/output"), Path("/tmp/out"))
        self.assertIn(str(directory / "source/scripts/evaluate_7_parameter_sensitivity_adl_interpretation.py"), args)
        self.assertEqual(args[args.index("--runs") + 1], "5")
        self.assertEqual(args[args.index("--artifact-namespace") + 1], "evaluation7_gpt62_sol_v1")
        self.assertNotIn("--skip-missing-runs", args)
        self.assertNotIn("--skip-missing-conditions", args)

    def test_environment_disables_api_and_passes_formal_release(self):
        directory = Path("/tmp/fixture-release")
        with patch.dict(os.environ, {"BPM_ALLOW_EXTERNAL_API": "1", "PYTHONPATH": "/wrong"}):
            env = environment(directory)
        self.assertEqual(env["BPM_ALLOW_EXTERNAL_API"], "0")
        self.assertEqual(env["BPM_GENERATION_RELEASE"], str(directory / "freeze_manifest.json"))
        self.assertNotIn("PYTHONPATH", env)

    def test_checked_link_refuses_existing_wrong_target(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "one").mkdir()
            (root / "two").mkdir()
            link_checked(root / "link", root / "one")
            link_checked(root / "link", root / "one")
            with self.assertRaises(ValueError):
                link_checked(root / "link", root / "two")

    def test_double_launch_is_rejected(self):
        from src.behavior_pattern_mining.evaluation.evaluation7_formal import exclusive_lock
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with exclusive_lock(root / "scoring.lock"), patch("subprocess.Popen") as spawn:
                with self.assertRaises(RuntimeError):
                    launch_scoring(root)
                spawn.assert_not_called()


if __name__ == "__main__":
    unittest.main()
