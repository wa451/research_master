"""Synthetic fixtures only: never load research patterns or collect human ratings."""

import csv
import json
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.behavior_pattern_mining.evaluation.human import (
    CANNOT_JUDGE, CRITERIA, PUBLIC_FIELDS, RATING_COLUMNS,
    aggregate_package, balanced_sample, generate_package, load_candidates,
    load_ratings, parse_rating, pattern_records, summarize_ratings, weighted_kappa,
)

ROOT = Path(__file__).resolve().parents[1]


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def candidate(number, model="model_a", method="method_a", band="Morning"):
    return {
        "visible": {"time_band": band, "state_sequence": ["S1", "S2"],
                    "sensor_state_context": {"states": [], "evidence": []},
                    "pattern_name": f"synthetic {number}", "adl_sequence": ["Meal"],
                    "rationale": "Synthetic fixture, not a research output"},
        "provenance": {"model": model, "method": method, "run_id": "1",
                       "source_index": number, "time_band": band, "source_path": "fixture.json"},
    }


class HumanInfrastructureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.pattern = self.root / "synthetic_pattern.json"
        self.context = self.root / "synthetic_context.json"
        self.manifest = self.root / "synthetic_manifest.json"
        dump(self.pattern, [{"time_band": "Morning", "state_sequence": ["S1", "S2"],
                             "pattern_name": "synthetic", "adl_sequence": ["Meal", "UnknownRaw"],
                             "rationale": "<script>not executable</script>", "model": "hidden-model",
                             "internal_metric": 0.99, "success_label": "not public"}])
        dump(self.context, {"states": {"S1": {"active_sensors": ["SENSOR_A"]},
                                       "S2": {"active_sensors": []}},
                            "time_bands": {"Morning": {"evidence": []}}, "internal_metric": 0.7})
        self.spec = {"artifact_set_id": "SYNTHETIC_TEST_ONLY", "final_patterns_confirmed": True,
                     "stn_boundary_corrected": True,
                     "sources": [{"model": "model_a", "method": "method_a", "run_id": "1",
                                  "pattern_path": self.pattern.name, "context_path": self.context.name}]}
        dump(self.manifest, self.spec)

    def tearDown(self):
        self.temp.cleanup()

    def rating_csv(self, rows, name="synthetic_ratings.csv"):
        path = self.root / name
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=RATING_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def rating(self, item="HE00001", rater="R1", value="3"):
        return {"anonymous_id": item, "rater_id": rater, "comment": "synthetic fixture", **{c: value for c in CRITERIA}}

    def test_blind_allowlist_and_html_escape(self):
        out = self.root / "package"
        generate_package(self.manifest, out, 1, 7)
        public = json.loads((out / "public/items.json").read_text())[0]
        self.assertEqual(set(public), {"anonymous_id", *PUBLIC_FIELDS})
        text = (out / "public/items.json").read_text()
        for hidden in ("model_a", "method_a", "run_id", "internal_metric", "success_label", "source_path"):
            self.assertNotIn(hidden, text)
        self.assertEqual(public["adl_sequence"], ["Meal", "UnknownRaw"])
        self.assertNotIn("<script>", (out / "public/items.html").read_text())
        key = json.loads((out / "private/blind_key.json").read_text())[0]
        self.assertEqual(key["model"], "model_a")
        self.assertEqual((out / "private").stat().st_mode & 0o777, 0o700)
        self.assertEqual((out / "private/blind_key.json").stat().st_mode & 0o777, 0o600)

    def test_deterministic_and_input_order_independent(self):
        records = [candidate(i, model=f"model_{i % 2}", method=f"method_{i % 3}") for i in range(40)]
        self.assertEqual(balanced_sample(records, 15, 7), balanced_sample(list(reversed(records)), 15, 7))
        self.assertNotEqual(balanced_sample(records, 15, 7)[0], balanced_sample(records, 15, 8)[0])

    def test_balanced_joint_strata_and_missing_strata(self):
        records = [candidate(i + 100 * m + 1000 * k, f"model_{m}", f"method_{k}") for m in range(2) for k in range(2) for i in range(10)]
        _, _, audit = balanced_sample(records, 12, 7)
        available = [r for r in audit["strata"] if r["available_unique"]]
        self.assertEqual([r["selected"] for r in available], [3] * 4)
        self.assertTrue(any(r["available_unique"] == 0 for r in audit["strata"]))

    def test_global_exact_duplicates_not_repeated(self):
        one = candidate(1)
        alias = candidate(1, model="model_b")
        public, private, audit = balanced_sample([one, alias, one], 1, 7)
        self.assertEqual(len(public), 1)
        self.assertEqual(len(private[0]["duplicate_provenance"]), 2)
        self.assertEqual(audit["unique_visible_items"], 1)
        with self.assertRaises(ValueError):
            balanced_sample([one, alias], 2, 7)

    def test_time_band_is_balanced_jointly_with_model_and_method(self):
        records = [candidate(i + 100 * m + 1000 * k, f"model_{m}", f"method_{k}", band)
                   for m in range(2) for k in range(2)
                   for band in ("Morning", "Daytime", "Night", "Midnight") for i in range(4)]
        public, _, audit = balanced_sample(records, 32, 7)
        self.assertEqual([row["selected"] for row in audit["strata"]], [2] * 16)
        self.assertEqual(len({row["anonymous_id"] for row in public}), 32)

    def test_package_bytes_are_reproducible(self):
        first, second = self.root / "first", self.root / "second"
        generate_package(self.manifest, first, 1, 7)
        generate_package(self.manifest, second, 1, 7)
        for path in first.rglob("*"):
            if path.is_file():
                self.assertEqual(path.read_bytes(), (second / path.relative_to(first)).read_bytes())

    def test_same_sequence_different_interpretations_retained(self):
        self.assertEqual(len(balanced_sample([candidate(1), candidate(2)], 2, 7)[0]), 2)

    def test_unconfirmed_artifacts_blocked(self):
        for flag in ("final_patterns_confirmed", "stn_boundary_corrected"):
            spec = {**self.spec, flag: False}
            dump(self.manifest, spec)
            with self.assertRaises(ValueError):
                generate_package(self.manifest, self.root / flag, 1, 7)
            self.assertFalse((self.root / flag).exists())

    def test_duplicate_source_path_rejected(self):
        self.spec["sources"] *= 2
        dump(self.manifest, self.spec)
        with self.assertRaises(ValueError):
            load_candidates(self.manifest)

    def test_free_text_leak_rejected_not_filtered(self):
        for leak in ("GPT-5.6 Sol", "method_a", "run 1", "F1", "Claude Fable 5", "proposed"):
            raw = json.loads(self.pattern.read_text())
            raw[0]["rationale"] = leak
            dump(self.pattern, raw)
            with self.assertRaises(ValueError):
                load_candidates(self.manifest)

    def test_sensor_context_required(self):
        dump(self.context, {"states": {}, "time_bands": {}})
        with self.assertRaises(ValueError):
            load_candidates(self.manifest)

    def test_other_source_identity_in_context_also_rejected(self):
        another = self.root / "second_synthetic.json"
        another.write_bytes(self.pattern.read_bytes())
        self.spec["sources"].append({**self.spec["sources"][0], "model": "model_b", "pattern_path": another.name})
        dump(self.manifest, self.spec)
        context = json.loads(self.context.read_text())
        context["states"]["S1"]["description"] = "model_b"
        dump(self.context, context)
        with self.assertRaises(ValueError):
            load_candidates(self.manifest)

    def test_full_and_strict_schemas_without_label_rewrite(self):
        raw = [{"sequence": ["S1", "S2"], "time_band_interpretations": {
            "Morning": {"パターン名": "full", "ADL系列ラベル": ["UnknownRaw", "Meal"], "解釈の根拠": "fixture"}}}]
        dump(self.pattern, raw)
        self.assertEqual(load_candidates(self.manifest)[0][0]["visible"]["adl_sequence"], ["UnknownRaw", "Meal"])
        with self.assertRaises(ValueError):
            list(pattern_records(["invalid"]))

    def test_no_overwrite_or_input_modification(self):
        inputs = [self.pattern, self.context, self.manifest]
        before = [p.read_bytes() for p in inputs]
        out = self.root / "existing"
        out.mkdir()
        with self.assertRaises(FileExistsError):
            generate_package(self.manifest, out, 1, 7)
        generate_package(self.manifest, self.root / "new", 1, 7)
        self.assertEqual(before, [p.read_bytes() for p in inputs])

    def test_rating_validation(self):
        for valid in range(1, 6):
            self.assertEqual(parse_rating(str(valid)), valid)
        self.assertIsNone(parse_rating(" "))
        self.assertEqual(parse_rating("cannot judge"), CANNOT_JUDGE)
        for bad in ("0", "6", "3.0", "2.5", "N/A", "NaN", "true"):
            with self.assertRaises(ValueError):
                parse_rating(bad)

    def test_invalid_sample_size(self):
        for size in (0, -1, 2):
            with self.assertRaises(ValueError):
                balanced_sample([candidate(1)], size, 7)

    def test_unknown_id_missing_rater_and_duplicate_ratings(self):
        for row in (self.rating(item="UNKNOWN"), self.rating(rater="")):
            path = self.rating_csv([row])
            with self.assertRaises(ValueError):
                load_ratings([path], {"HE00001"})
        path = self.rating_csv([self.rating(), self.rating()])
        with self.assertRaises(ValueError):
            load_ratings([path], {"HE00001"})

    def test_bad_header_and_malformed_row_rejected(self):
        path = self.root / "bad.csv"
        path.write_text("anonymous_id,rater_id\nHE00001,R1\n")
        with self.assertRaises(ValueError):
            load_ratings([path], {"HE00001"})
        self.rating_csv([self.rating()], "bad.csv")
        with path.open("a") as handle:
            handle.write("HE00001,R2,3\n")
        with self.assertRaises(ValueError):
            load_ratings([path], {"HE00001"})

    def test_blank_and_cannot_judge_not_zero_imputed(self):
        raw = [self.rating(value="1"), self.rating(item="HE00002", value="5"),
               self.rating(item="HE00003", value="Cannot judge"), self.rating(item="HE00004", value="")]
        ids = {f"HE{i:05d}" for i in range(1, 6)}
        rows = load_ratings([self.rating_csv(raw)], ids)
        summary, _, metadata = summarize_ratings(rows, ids)
        for item in summary:
            self.assertEqual(item["mean"], 3)
            self.assertAlmostEqual(item["sd"], 8 ** 0.5)
            self.assertEqual(item["median"], 3)
            self.assertEqual(item["n_valid"], 2)
            self.assertEqual(item["n_cannot_judge"], 1)
            self.assertEqual(item["n_missing"], 2)
            self.assertEqual(sum(item[f"rating_{i}"] for i in range(1, 6)), 2)
        self.assertEqual(metadata["absent_item_rater_rows"], 1)

    def test_cannot_judge_is_per_criterion(self):
        raw = self.rating(value="4")
        raw["adl_correctness"] = "Cannot judge"
        rows = load_ratings([self.rating_csv([raw])], {"HE00001"})
        summary, _, _ = summarize_ratings(rows, {"HE00001"})
        self.assertIsNone(summary[0]["mean"])
        self.assertEqual(summary[1]["mean"], 4)
        self.assertIsNone(summary[1]["sd"])

    def test_expected_roster_counts_wholly_absent_raters(self):
        rows = load_ratings([self.rating_csv([self.rating()])], {"HE00001"})
        summary, pairs, metadata = summarize_ratings(rows, {"HE00001"}, ["R1", "R2", "R3"])
        self.assertEqual(summary[0]["n_missing"], 2)
        self.assertEqual(metadata["n_raters"], 3)
        self.assertEqual(len(pairs), 15)
        with self.assertRaises(ValueError):
            summarize_ratings(rows, {"HE00001"}, ["R2"])

    def test_weighted_kappa_reference_values_and_na(self):
        self.assertEqual(weighted_kappa([(1, 1), (5, 5)])["kappa"], 1)
        self.assertEqual(weighted_kappa([(1, 5), (5, 1)])["kappa"], -1)
        self.assertAlmostEqual(weighted_kappa([(1, 2), (2, 2), (3, 4), (4, 4), (5, 5)])["kappa"], 14 / 19)
        self.assertIsNone(weighted_kappa([(3, 3), (3, 3)])["kappa"])
        self.assertEqual(weighted_kappa([])["status"], "insufficient_pairs")

    def test_pairwise_agreement_excludes_cannot_judge_and_blanks(self):
        raw = [self.rating(rater="R1", value="1"), self.rating(rater="R2", value="1"),
               self.rating(item="HE00002", rater="R1", value="5"), self.rating(item="HE00002", rater="R2", value="5"),
               self.rating(item="HE00003", rater="R1", value="Cannot judge"), self.rating(item="HE00003", rater="R2", value="4")]
        rows = load_ratings([self.rating_csv(raw)], {"HE00001", "HE00002", "HE00003"})
        _, agreement, _ = summarize_ratings(rows, {"HE00001", "HE00002", "HE00003"})
        self.assertEqual(agreement[0]["n_paired"], 2)
        self.assertEqual(agreement[0]["kappa"], 1)

    def test_generated_template_is_unrated_and_header_only_repo_template(self):
        out = self.root / "package"
        generate_package(self.manifest, out, 1, 7)
        with (out / "public/rating_template.csv").open() as handle:
            row = list(csv.DictReader(handle))[0]
        self.assertTrue(all(row[c] == "" for c in CRITERIA))
        with (ROOT / "rating_template.csv").open() as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(reader.fieldnames, list(RATING_COLUMNS))
            self.assertEqual(list(reader), [])

    def test_offline_cli_roundtrip_with_synthetic_fixtures(self):
        out = self.root / "synthetic_package"
        subprocess.run([sys.executable, str(ROOT / "generate_blind_items.py"), "--manifest", str(self.manifest), "--sample-size", "1", "--output-dir", str(out)], check=True, capture_output=True)
        ratings = self.rating_csv([self.rating(value="Cannot judge")])
        summary_dir = self.root / "synthetic_summary"
        subprocess.run([sys.executable, str(ROOT / "aggregate_ratings.py"), "--items", str(out / "public/items.json"), "--ratings", str(ratings), "--output-dir", str(summary_dir)], check=True, capture_output=True)
        summary = json.loads((summary_dir / "summary.json").read_text())
        self.assertEqual(summary["metadata"]["llm_api_calls"], 0)
        self.assertIsNone(summary["criteria"][0]["mean"])
        with self.assertRaises(FileExistsError):
            aggregate_package(out / "public/items.json", [ratings], summary_dir)

    def test_empty_ratings_rejected(self):
        with self.assertRaises(ValueError):
            load_ratings([self.rating_csv([])], {"HE00001"})

    def test_functions_work_when_network_connections_forbidden(self):
        with patch.object(socket, "create_connection", side_effect=AssertionError("network forbidden")):
            generate_package(self.manifest, self.root / "offline", 1, 7)
            path = self.rating_csv([self.rating()])
            aggregate_package(self.root / "offline/public/items.json", [path], self.root / "offline_summary")


if __name__ == "__main__":
    unittest.main()
