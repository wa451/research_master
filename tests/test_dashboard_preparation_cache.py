"""Offline tests for verified dashboard reuse of state-network preparation."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.batch_runner import create_batch_artifacts, run_batch_plan
from app.utils import CommandResult
from app.command_builder import EvaluationStep
from app.streamlit_app import batch_target_steps
from app.preparation_cache import (
    check_preparation_cache, locked_preparation_cache, mark_preparation_started, save_preparation_cache,
)


class PreparationCacheTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for name in (".venv/bin/python", ".venv/pyvenv.cfg", "src/example.py",
                     "scripts/run_build_network_from_labeled_casas.py", "scripts/evaluate_adl_labels.py",
                     "app/preparation_cache.py", "experiment_config.py",
                     "pyproject.toml", "uv.lock", "configs/default.yaml", "input.txt", "map.json"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
        self.table = self.root / "state/table.txt"
        self.network = self.root / "picture/example/state_transition_all.json"
        self.step = {"command": [str(self.root / ".venv/bin/python"),
            "scripts/run_build_network_from_labeled_casas.py", "--labeled-casas", str(self.root / "input.txt"),
            "--sensor-map", str(self.root / "map.json"), "--sensor-representation", "individual",
            "--days", "14", "--n-states", "10", "--hamming-threshold", "2",
            "--smoothing-window-sec", "5"], "expected_outputs": [str(self.table), str(self.network)]}
        prefix = patch("app.preparation_cache.sys.prefix", str(self.root / ".venv"))
        prefix.start()
        self.addCleanup(prefix.stop)

    def outputs(self):
        paths = [self.table, self.network]
        for band in ("Morning", "Daytime", "Night", "Midnight"):
            paths.extend([self.network.with_name(f"state_transition_{band}.json"),
                          self.network.with_name(f"state_transition_{band}.png")])
        return paths

    def populate(self):
        for path in self.outputs():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(path.name)

    def test_identical_inputs_and_outputs_are_reused(self):
        with locked_preparation_cache(self.step, self.root) as record:
            status, fingerprint = check_preparation_cache(self.step, self.root, record)
            self.assertEqual(status, "missing")
            mark_preparation_started(record, fingerprint)
            self.populate()
            save_preparation_cache(self.step, self.root, record, fingerprint)
            self.assertEqual(check_preparation_cache(self.step, self.root, record)[0], "reused")

    def test_unverified_existing_or_changed_artifacts_are_not_reused(self):
        with locked_preparation_cache(self.step, self.root) as record:
            self.populate()
            with self.assertRaisesRegex(ValueError, "検証記録がありません"):
                check_preparation_cache(self.step, self.root, record)
            for path in self.outputs():
                path.unlink()
            _, fingerprint = check_preparation_cache(self.step, self.root, record)
            mark_preparation_started(record, fingerprint)
            self.populate()
            save_preparation_cache(self.step, self.root, record, fingerprint)
            (self.root / "input.txt").write_text("changed")
            with self.assertRaisesRegex(ValueError, "変化しました"):
                check_preparation_cache(self.step, self.root, record)
            (self.root / "input.txt").write_text("input.txt")
            self.network.write_text("changed")
            with self.assertRaisesRegex(ValueError, "変化しました"):
                check_preparation_cache(self.step, self.root, record)

    def test_interrupted_owned_preparation_can_resume(self):
        with locked_preparation_cache(self.step, self.root) as record:
            _, fingerprint = check_preparation_cache(self.step, self.root, record)
            mark_preparation_started(record, fingerprint)
            self.table.parent.mkdir(parents=True)
            self.table.write_text("partial")
            self.assertEqual(check_preparation_cache(self.step, self.root, record)[0], "missing")
            self.populate()
            save_preparation_cache(self.step, self.root, record, fingerprint)
            self.assertEqual(check_preparation_cache(self.step, self.root, record)[0], "reused")

    def test_source_parameter_change_and_missing_output_reject_reuse(self):
        with locked_preparation_cache(self.step, self.root) as record:
            _, fingerprint = check_preparation_cache(self.step, self.root, record)
            mark_preparation_started(record, fingerprint)
            self.populate()
            save_preparation_cache(self.step, self.root, record, fingerprint)
            (self.root / "src/example.py").write_text("changed code")
            with self.assertRaisesRegex(ValueError, "変化しました"):
                check_preparation_cache(self.step, self.root, record)
            (self.root / "src/example.py").write_text("src/example.py")
            changed = {**self.step, "command": self.step["command"][:-1] + ["0"]}
            with self.assertRaisesRegex(ValueError, "変化しました"):
                check_preparation_cache(changed, self.root, record)
            self.outputs()[-1].unlink()
            with self.assertRaisesRegex(ValueError, "欠落"):
                check_preparation_cache(self.step, self.root, record)

    def test_batch_reuses_verified_preparation_across_models(self):
        calls = []

        def fake_run(command, *, log_path, **kwargs):
            calls.append(command)
            self.populate()
            return CommandResult(0, 1.0, log_path, "complete")

        for index, model in enumerate(("sol", "opus"), start=1):
            log_dir = self.root / f"logs/{index}"
            plan_path = log_dir / "plan.json"
            step = {**self.step, "index": 1, "step_id": "network", "title": "network",
                    "required_inputs": [str(self.root / "input.txt"), str(self.root / "map.json")],
                    "log_path": str(log_dir / "network.log")}
            plan = {"evaluation": "評価7", "model_id": model, "model_label": model,
                    "batch_mode": "前処理を検証して再利用 + 評価本体", "dry_run": False,
                    "project_root": str(self.root), "log_root": str(log_dir),
                    "model_environment": {"BEDROCK_MODEL_ID": model}, "steps": [step]}
            create_batch_artifacts(plan_path, plan)
            with patch("app.batch_runner.run_command", side_effect=fake_run):
                status = run_batch_plan(plan_path)
            self.assertEqual(status["status"], "succeeded")
            self.assertEqual(status["steps"][0]["status"], "succeeded" if index == 1 else "reused")
        self.assertEqual(len(calls), 1)

    def test_verified_mode_checks_network_and_generation_even_with_outputs(self):
        existing = self.root / "existing.json"
        existing.write_text("[]")
        network = EvaluationStep("eval7_test_build_network", "network", "", self.step["command"], [], [existing])
        llm = EvaluationStep("eval7_test_llm", "LLM", "", ["python", "scripts/run_llm_extraction.py"], [], [existing])
        final = EvaluationStep("eval7_evaluate", "evaluation", "", ["python", "score.py"], [], [existing])
        steps = batch_target_steps([network, llm, final], "前処理を検証して再利用 + 評価本体")
        self.assertEqual([step.step_id for step in steps], [network.step_id, llm.step_id, final.step_id])

    def test_batch_reports_unverified_existing_output_without_running(self):
        self.populate()
        log_dir = self.root / "logs/unverified"
        plan_path = log_dir / "plan.json"
        step = {**self.step, "index": 1, "step_id": "network", "title": "network",
                "required_inputs": [str(self.root / "input.txt"), str(self.root / "map.json")],
                "log_path": str(log_dir / "network.log")}
        plan = {"evaluation": "評価7", "model_id": "sol", "model_label": "sol",
                "batch_mode": "前処理を検証して再利用 + 評価本体", "dry_run": False,
                "project_root": str(self.root), "log_root": str(log_dir), "steps": [step]}
        create_batch_artifacts(plan_path, plan)
        with patch("app.batch_runner.run_command") as invoke:
            status = run_batch_plan(plan_path)
        invoke.assert_not_called()
        self.assertEqual(status["status"], "failed")
        self.assertEqual(status["steps"][0]["status"], "failed")
        self.assertIn("検証記録がありません", status["steps"][0]["error"])

    def test_state_series_only_reuses_after_checking_table(self):
        self.table.parent.mkdir(parents=True)
        self.table.write_text("state definition")
        series = self.root / "output/sol/state_series.csv"
        step = {"command": [str(self.root / ".venv/bin/python"), "scripts/evaluate_adl_labels.py",
            "--labeled-casas", str(self.root / "input.txt"), "--state-table", str(self.table),
            "--sensor-map", str(self.root / "map.json"), "--sensor-representation", "individual",
            "--output-dir", str(series.parent), "--write-state-series", str(series),
            "--hamming-threshold", "2", "--state-series-preprocessing", "network-equivalent",
            "--smoothing-window-sec", "5", "--state-series-only"], "expected_outputs": [str(series)]}
        with locked_preparation_cache(step, self.root) as record:
            _, fingerprint = check_preparation_cache(step, self.root, record)
            mark_preparation_started(record, fingerprint)
            series.parent.mkdir(parents=True)
            series.write_text("start,end,state\n")
            save_preparation_cache(step, self.root, record, fingerprint)
            self.assertEqual(check_preparation_cache(step, self.root, record)[0], "reused")
            self.table.write_text("different state definition")
            with self.assertRaisesRegex(ValueError, "変化しました"):
                check_preparation_cache(step, self.root, record)


if __name__ == "__main__":
    unittest.main()
