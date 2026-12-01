"""Check the score-only dashboard command and missing saved artifacts."""
import argparse
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import aruba_scoring
from scripts import evaluate_adl_correspondence as eval5
from src.behavior_pattern_mining.generation_release import sha256
from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import verify_evaluation5_reuse
from scripts.run_saved_pattern_scoring import input_inventory


class SavedPatternScoringTests(unittest.TestCase):
    def test_eval5_reuse_rejects_changed_frozen_postprocessing_code(self):
        model = "us.anthropic.claude-opus-5-5"
        source = {"sha256": "source", "payload": {
            "protocol": {"protocol_id": "evaluation8_opus55_v1", "models": [model]},
            "protocol_path": "configs/evaluation8_opus55.json",
            "files": {"extractor.py": "original"}, "environment": {},
        }}
        target = deepcopy(source)
        target["sha256"] = "target"
        target["payload"]["protocol"]["protocol_id"] = "evaluation5_opus55_v1"
        target["payload"]["protocol_path"] = "configs/evaluation5_opus55.json"
        target["payload"]["files"]["extractor.py"] = "different"
        with patch("src.behavior_pattern_mining.generation_release.check_release", return_value=target), \
             patch("scripts.run_aruba_154_generation.build_plan") as build:
            with self.assertRaisesRegex(ValueError, "frozen generation code"):
                verify_evaluation5_reuse(source, Path("target"), Path("inputs"), Path("patterns"))
            build.assert_not_called()

    def test_eval5_verifies_shared_bundle_by_input_contents_and_extraction_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            args = eval5.parse_args(["--state-series", "unused", "--labeled-casas", "unused",
                                     "--state-definition", "unused"])
            args.baseline_manifest = root / "baseline_manifest.json"
            args.shared_baseline_paths = {}
            eval5.use_shared_baseline_directory(args, root)
            args.baseline_cache_dir.mkdir()
            methods = dict(eval5.SHARED_BASELINE_NAMES)
            for method in (*eval5.FP_GROWTH_METHODS, eval5.TRANSITION_METHOD):
                methods[method] = f"cache/evaluation5_{method}_fixture.csv"
            outputs = {}
            for method, name in methods.items():
                path = root / name
                path.write_text("fixture")
                outputs[method] = {"path": name, "sha256": sha256(path)}

            def preparation(prefix):
                inputs = {key: f"{prefix}/{key}" for key in
                          ("source", "sensor_map", "state_table", "state_series", "selection_manifest")}
                return {**inputs, "files": {path: key for key, path in inputs.items()},
                        "days": 154, "n_states": 15, "hamming_threshold": 0, "smoothing_window_sec": 5}

            period = datetime(2010, 11, 4), datetime(2011, 4, 7)
            args.baseline_manifest.write_text(json.dumps({
                "schema_version": 1, "outputs": outputs,
                "contract": eval5.baseline_input_contract(args, preparation("sol"), period),
            }))
            eval5.validate_shared_baselines(args, preparation("opus"), period)
            self.assertEqual(eval5.baseline_cache_path(args, "fp_growth", "fp_growth", period),
                             root / methods["fp_growth"])
            different = preparation("opus")
            different["files"][different["state_series"]] = "changed"
            with self.assertRaisesRegex(ValueError, "baseline inputs"):
                eval5.validate_shared_baselines(args, different, period)
            (root / methods["rule_light"]).write_text("changed")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                eval5.validate_shared_baselines(args, preparation("opus"), period)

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
