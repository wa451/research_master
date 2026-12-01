"""Check the score-only dashboard command and missing saved artifacts."""
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import aruba_scoring
from scripts import evaluate_adl_correspondence as eval5
from scripts.run_saved_pattern_scoring import input_inventory


class SavedPatternScoringTests(unittest.TestCase):
    def test_eval5_refuses_to_build_an_absent_fp_cache(self):
        with tempfile.TemporaryDirectory() as folder:
            args = argparse.Namespace(use_baseline_cache=True, saved_baselines_only=True)
            with patch.object(eval5, "baseline_cache_path", return_value=Path(folder) / "missing.csv"), \
                 patch.object(eval5, "build_fp_growth_baseline_patterns") as generate:
                with self.assertRaisesRegex(FileNotFoundError, "saved FP-Growth caches"):
                    eval5.load_or_build_fp_growth_baselines(args, [], None)
                generate.assert_not_called()

    def test_inventory_captures_content_and_link_target(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            artifact = root / "data.json"
            artifact.write_text("[]")
            link = root / "link"
            link.symlink_to("data.json")
            first = input_inventory([root])
            self.assertEqual(first[str(link)]["link"], "data.json")
            artifact.write_text("[1]")
            self.assertNotEqual(first, input_inventory([root]))

    def test_web_dispatches_the_same_command_as_cli(self):
        from streamlit.testing.v1 import AppTest
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            release, inputs, generated = [root / name for name in ("release", "inputs", "generated")]
            inputs.mkdir()
            (inputs / "input_preparation_154.json").write_text(json.dumps({
                "n_states": 15, "hamming_threshold": 0, "state_series": "state.csv",
                "source": "aruba.txt", "state_table": "state.txt",
            }))
            protocol = {"protocol_id": "protocol", "run_ids": [1, 2, 3, 4, 5],
                        "aruba": {"match_mode": "exact", "min_overlap_ratio_for_true_label": 0.1}}
            settings = {"evaluation": "評価8", "formal_selection": (str(root / "selection.json"), 15, 0),
                        "model_results_root": str(root / "results"), "dry_run": False}
            argv, destination = aruba_scoring.scoring_command(
                release, settings, inputs, generated, protocol, repo=root)
            ui_source = f"""
from pathlib import Path
from app.aruba_scoring import render_scoring
render_scoring(Path({str(root)!r}), Path({str(release)!r}), {settings!r},
               Path({str(inputs)!r}), Path({str(generated)!r}), [True], Path("generation.lock"))
"""
            app = AppTest.from_string(ui_source)
            with patch.object(aruba_scoring, "generation_complete", return_value=True), \
                 patch.object(aruba_scoring, "verified_release", return_value={"payload": {"protocol": protocol}}), \
                 patch.object(aruba_scoring, "_launch") as launch:
                app.run()
                self.assertFalse(app.exception)
                app.button[0].click().run()
                self.assertFalse(app.exception)
                self.assertEqual(launch.call_args.args[0], argv)
                self.assertEqual(launch.call_args.kwargs["target"], destination)
                eval5_app = AppTest.from_string(ui_source.replace("評価8", "評価5")).run()
                self.assertFalse(eval5_app.exception)
                self.assertTrue(eval5_app.button[0].disabled)
                self.assertIn("frequency", eval5_app.warning[0].value)
