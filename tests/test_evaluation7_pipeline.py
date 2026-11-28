"""Offline integration from synthetic sensors through formal Evaluation 10 preparation."""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.behavior_pattern_mining.generation_release import source_paths


def run_worker(root):
    from datetime import datetime, timedelta
    from experiment_config import current_model_results_root, current_model_output_root
    from scripts import evaluate_7_parameter_sensitivity_adl_interpretation as eval7
    from scripts import evaluate_10_switchbot as eval10
    from scripts import evaluate_8_frequency_stratified_adl_consistency as eval8
    from scripts import evaluate_adl_correspondence as eval5
    from scripts import evaluate_6_compare_adl_interpretation_set as eval6
    from scripts import evaluate_6_strict_ablation as strict_score
    from scripts import run_evaluation6_strict_ablation as strict_generate
    from scripts.prepare_aruba_offline import fixed_table_series
    from src.behavior_pattern_mining.evaluation.adl import write_state_series_csv
    from src.behavior_pattern_mining.generation_release import freeze, check_release
    from src.behavior_pattern_mining.llm import pattern_extractor
    from src.behavior_pattern_mining.llm import direct_log_extractor
    from src.behavior_pattern_mining.llm.provenance import generation_contract, ensure_generation_contract
    from src.behavior_pattern_mining.visualization.state_transition_visualizer import StateTransitionVisualizer

    root = Path(root)
    protocol_path = root / "configs/test_protocol.json"
    release_path = root / "test_release.json"
    release = freeze(root, protocol_path, release_path)
    assert check_release(release_path, root) == release
    os.environ.update(BPM_GENERATION_RELEASE=str(release_path), LLM_PROVIDER="bedrock",
                      BEDROCK_MODEL_ID="us.openai.gpt-5.6-sol", AWS_REGION="us-east-2")
    os.environ.pop("BPM_ALLOW_EXTERNAL_API", None)

    synthetic = root / "synthetic"
    synthetic.mkdir()
    train_csv = synthetic / "train.csv"
    raw_log = synthetic / "events.txt"
    start = datetime(2020, 1, 1)
    with train_csv.open("w", newline="", encoding="utf-8") as csv_file, raw_log.open("w", encoding="utf-8") as raw:
        writer = csv.writer(csv_file)
        for day in range(220):
            date = (start + timedelta(days=day)).strftime("%Y-%m-%d")
            for hour, value in (("01:00:00", "ON"), ("02:00:00", "OFF"),
                                ("07:00:00", "ON"), ("08:00:00", "OFF"),
                                ("12:00:00", "ON"), ("13:00:00", "OFF"),
                                ("19:00:00", "ON"), ("20:00:00", "OFF")):
                annotation = " Meal_Preparation begin" if day == 0 and hour == "01:00:00" else ""
                raw.write(f"{date} {hour} M1 {value}{annotation}\n")
                if day < 14:
                    writer.writerow((date, hour, "M1", value))
        end_date = (start + timedelta(days=220)).strftime("%Y-%m-%d")
        raw.write(f"{end_date} 00:00:00 M1 OFF Meal_Preparation end\n")
    sensor_map = synthetic / "sensor_map.json"
    sensor_map.write_text(json.dumps({"M1": "M1"}))
    truth = synthetic / "truth.csv"
    truth.write_text("start_time,end_time,raw_label,adl_category\n2020-01-01 00:00:00,2020-08-08 00:00:00,Meal_Preparation,Meal\n")

    visualizer = StateTransitionVisualizer(n_representative_states=2, hamming_threshold=0,
                                          data_duration_days=14, smoothing_window_sec=5)
    events = visualizer.load_data(str(train_csv))
    visualizer.create_state_vectors(events)
    visualizer.extract_representative_states()
    visualizer.map_to_representative_states()
    visualizer.compute_transition_matrix()
    visualizer.compute_transition_matrix_by_modes()
    namespace = "offline_integration"
    condition = "aruba_individual_2_0_14days"
    network_dir = current_model_output_root() / namespace / "inputs" / condition
    network_dir.mkdir(parents=True)
    table = network_dir / "states.txt"
    visualizer.save_state_table(str(table))
    for band in ("Morning", "Daytime", "Night", "Midnight"):
        visualizer.export_mode_to_json(band, str(network_dir / f"state_transition_{band}.json"))
    state_path = current_model_output_root() / namespace / f"6_adl_evaluation_{condition}" / "state_series.csv"
    intervals = fixed_table_series(raw_log, table, sensor_map, 0, 5, {})
    write_state_series_csv(intervals, state_path)
    training_end = start + timedelta(days=14)
    expected_intervals = [(item.start, item.end, visualizer._state_to_label(item.state))
                          for item in visualizer._state_intervals()]
    prepared_intervals = [(item.start_time, min(item.end_time, training_end), item.state_id)
                          for item in intervals if item.start_time < training_end]
    assert prepared_intervals == expected_intervals

    from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import write_14_preparation
    write_14_preparation(raw_log, sensor_map, network_dir, state_path, release, 2, 0)
    patterns_dir = current_model_results_root() / namespace / condition
    prompts = []
    runtime_configs = []
    morning_response = json.dumps([{"パターン名": "朝の活動", "ADL系列ラベル": ["Meal"],
                                    "解釈の根拠": "人工データのテスト", "遷移のパターン": ["状態1", "状態2"]}], ensure_ascii=False)
    def fake_llm(config, message):
        prompts.append(message)
        runtime_configs.append(config)
        return (morning_response if len(prompts) == 1 else "[]"), "mock", {"prompt_tokens": 1, "response_tokens": 1, "total_tokens": 2}, 0.01

    with patch.object(pattern_extractor, "call_llm", side_effect=fake_llm):
        pattern_extractor.main(days=14, input_modes_dir=network_dir, output_dir=patterns_dir,
                               runs=1, n_states=2, hamming_threshold=0,
                               dataset_name="aruba_individual",
                               expected_model_id="us.openai.gpt-5.6-sol")
    contract = json.loads((patterns_dir / "generation_contract.json").read_text())
    expected_prompts = [pattern_extractor.build_mode_user_message(network_dir / f"state_transition_{band}.json")
                        for band in ("Morning", "Daytime", "Night", "Midnight")]
    assert prompts == expected_prompts
    assert list(contract["payload"]["requests"].values()) == expected_prompts
    assert contract["payload"]["formal_release_sha256"] == release["sha256"]
    morning_path = network_dir / "state_transition_Morning.json"
    original_network = morning_path.read_text()
    changed_network = json.loads(original_network)
    changed_network["nodes"][0]["avg_duration_minutes_per_day"] += 1
    morning_path.write_text(json.dumps(changed_network, ensure_ascii=False))
    changed_messages = {path.name: pattern_extractor.build_mode_user_message(path)
                        for path in pattern_extractor.find_mode_json_files(network_dir)}
    changed_contract = generation_contract(runtime_configs[0], changed_messages, contract["payload"]["context"])
    try:
        ensure_generation_contract(patterns_dir, changed_contract)
    except ValueError:
        pass
    else:
        raise AssertionError("changed STN was accepted by the generation contract")
    morning_path.write_text(original_network)
    for band, expected_prompt in zip(("Morning", "Daytime", "Night", "Midnight"), expected_prompts):
        raw = patterns_dir / "llm_mode_records_run1" / f"state_transition_{band}_raw.txt"
        assert raw.read_text() == (morning_response if band == "Morning" else "[]")
        metrics = json.loads((raw.parent / f"state_transition_{band}_metrics.json").read_text())
        assert metrics["run"] == 1 and metrics["model"] == "us.openai.gpt-5.6-sol"
        request = json.loads((patterns_dir / "requests" / f"run1_state_transition_{band}_attempt1.json").read_text())
        assert request["payload"]["messages"][0]["content"] == expected_prompt

    evaluation_dir = current_model_results_root() / namespace / "evaluation7"
    pattern_template = str(current_model_results_root() / namespace / "aruba_individual_{n_states}_{hamming_threshold}_{days}days" / "llm_sequences_modes_{n_states}_{hamming_threshold}_{days}days_{run}.json")
    state_template = str(current_model_output_root() / namespace / "6_adl_evaluation_aruba_individual_{n_states}_{hamming_threshold}_{days}days" / "state_series.csv")
    args = ["evaluation7", "--dataset", "aruba", "--sensor-representation", "individual",
            "--n-states-list", "2", "--hamming-thresholds", "0", "--runs", "1",
            "--artifact-namespace", namespace, "--patterns-template", pattern_template,
            "--state-series-template", state_template, "--output-dir", str(evaluation_dir),
            "--adl-intervals", str(truth), "--labeled-casas", str(raw_log)]
    with patch.object(sys, "argv", args):
        eval7.main()
    with (evaluation_dir / "evaluation7_condition_summary_by_run.csv").open(encoding="utf-8", newline="") as stream:
        score = next(csv.DictReader(stream))
    assert int(score["num_patterns"]) == 1
    assert int(score["num_pattern_occurrences"]) > 0
    manifest = evaluation_dir / "evaluation7_best_condition_manifest.json"
    selected = json.loads(manifest.read_text())
    assert (selected["n_states"], selected["hamming_threshold"]) == (2, 0)
    assert (evaluation_dir / "evaluation7_completion.json").is_file()

    table_location = root / "state" / f"{condition}.txt"
    table_location.parent.mkdir()
    shutil.copyfile(table, table_location)
    direct_dir = current_model_results_root() / namespace / f"llm_direct_{condition}_time_split"
    with patch.object(direct_log_extractor, "INPUT_LOG_PATH", raw_log), \
         patch.object(direct_log_extractor, "call_llm", return_value=("[]", "mock", {}, 0.01)):
        direct_log_extractor.main(log_days=14, state_days=14, runs=1, n_states=2,
                                  hamming_threshold=0, smoothing_window_sec=5,
                                  dataset_name="aruba_individual", sensor_map_path=sensor_map,
                                  output_dir=direct_dir, llm_only_time_mode="split",
                                  best_condition_manifest=manifest)
    full_args = ["eval6", "--best-condition-manifest", str(manifest), "--runs", "1",
                 "--adl-intervals", str(truth), "--labeled-casas", str(raw_log)]
    with patch.object(sys, "argv", full_args):
        eval6.main()
    wrong_truth_args = list(full_args)
    wrong_truth_args[wrong_truth_args.index("--labeled-casas") + 1] = str(truth)
    with patch.object(sys, "argv", wrong_truth_args):
        try:
            eval6.main()
        except ValueError:
            pass
        else:
            raise AssertionError("Evaluation 6 accepted truth from a different source")
    strict_args = ["strict_generate", "--best-condition-manifest", str(manifest), "--runs", "1",
                   "--input-modes-dir", str(network_dir)]
    with patch.object(sys, "argv", strict_args), \
         patch.object(direct_log_extractor, "INPUT_LOG_PATH", raw_log), \
         patch.object(strict_generate, "sensor_map_path", return_value=sensor_map), \
         patch.object(strict_generate, "call_llm", return_value=("[]", "mock", {}, 0.01)):
        strict_generate.main()
    annotated = synthetic / "annotated.txt"
    shutil.copyfile(raw_log, annotated)
    strict_eval_dir = current_model_results_root() / namespace / "strict_evaluation"
    with patch.object(sys, "argv", ["strict_score", "--best-condition-manifest", str(manifest),
                                     "--runs", "1", "--labeled-casas", str(annotated),
                                     "--output-dir", str(strict_eval_dir)]):
        strict_score.main()
    from src.behavior_pattern_mining.evaluation.evaluation6_completion import verify_completion
    full_dir = current_model_results_root() / namespace / "6_adl_match_individual_holdout_test_direct_time_split" / "2_0_14days"
    for result_dir, mode in ((full_dir, "full"), (strict_eval_dir, "strict")):
        completion = result_dir / "evaluation6_completion.json"
        record = verify_completion(completion, release, expected_mode=mode)
        assert record["comparison"] == mode
        assert record["n_states"] == 2 and record["hamming_threshold"] == 0
        assert record["planned_runs"] == [1]
        try:
            verify_completion(completion, release, expected_mode="strict" if mode == "full" else "full")
        except ValueError:
            pass
        else:
            raise AssertionError("Full/Strict comparison was mixed")
        detail_name = ("evaluation6_pattern_set_details_by_method.csv" if mode == "full"
                       else "evaluation6_strict_ablation_details.csv")
        detail = result_dir / detail_name
        original_detail = detail.read_bytes()
        detail.write_bytes(original_detail + b"changed")
        try:
            verify_completion(completion, release, expected_mode=mode)
        except ValueError:
            pass
        else:
            raise AssertionError("modified Evaluation 6 details were accepted")
        detail.write_bytes(original_detail)
        original_completion = completion.read_text()
        modified = json.loads(original_completion)
        modified["completed_method_runs"].append(modified["completed_method_runs"][0])
        completion.write_text(json.dumps(modified))
        try:
            verify_completion(completion, release, expected_mode=mode)
        except ValueError:
            pass
        else:
            raise AssertionError("duplicate Evaluation 6 run was accepted")
        completion.write_text(original_completion)
        for field, replacement in (
            ("completed_method_runs", record["completed_method_runs"][:-1]),
            ("model_id", "other-model"),
            ("n_states", 999),
            ("formal_release_sha256", "different-release"),
        ):
            changed = dict(record)
            changed[field] = replacement
            completion.write_text(json.dumps(changed))
            try:
                verify_completion(completion, release, expected_mode=mode)
            except ValueError:
                pass
            else:
                raise AssertionError(f"invalid Evaluation 6 {field} was accepted")
        completion.write_text(original_completion)
        changed = json.loads(original_completion)
        directories = changed["method_directories"]
        directories["proposed"], directories["direct"] = directories["direct"], directories["proposed"]
        completion.write_text(json.dumps(changed))
        try:
            verify_completion(completion, release, expected_mode=mode)
        except ValueError:
            pass
        else:
            raise AssertionError("swapped Evaluation 6 methods were accepted")
        completion.write_text(original_completion)
    # Change an actual generation condition while keeping its contract checksum valid.
    from src.behavior_pattern_mining.generation_release import digest
    strict_direct = Path(json.loads((strict_eval_dir / "evaluation6_completion.json").read_text())
                         ["method_directories"]["direct"]["path"])
    for contract_path, mode in ((direct_dir / "generation_contract.json", "full"),
                                (strict_direct / "generation_contract.json", "strict")):
        original_contract = contract_path.read_text()
        changed = json.loads(original_contract)
        if mode == "full":
            changed["payload"]["context"]["K"] = 999
        else:
            changed["payload"]["context"]["provenance"]["n_states"] = 999
        changed["sha256"] = digest(changed["payload"])
        contract_path.write_text(json.dumps(changed))
        try:
            if mode == "full":
                with patch.object(sys, "argv", full_args):
                    eval6.main()
            else:
                with patch.object(sys, "argv", ["strict_score", "--best-condition-manifest", str(manifest),
                                                "--runs", "1", "--labeled-casas", str(annotated),
                                                "--output-dir", str(strict_eval_dir)]):
                    strict_score.main()
        except ValueError:
            pass
        else:
            raise AssertionError(f"{mode} accepted a different generation condition")
        finally:
            contract_path.write_text(original_contract)
    # Exercise actual Evaluation 8 aggregation from the Evaluation 6 output.
    eval8_output = current_model_results_root() / namespace / "evaluation8_comparison"
    eval8_args = ["eval8", "--analysis-scope", "comparison_14days", "--evaluation6-details",
                  str(full_dir / "evaluation6_pattern_set_details_by_method.csv"), "--output-dir", str(eval8_output)]
    with patch.object(sys, "argv", eval8_args):
        eval8.main()
    comparison = json.loads((eval8_output / "evaluation8_summary.json").read_text())
    assert comparison["analysis_scope"] == "comparison_14days"
    assert comparison["runs_evaluated"] == [1]
    assert comparison["input_summary"]["formal_upstream"]["n_states"] == 2
    with (eval8_output / "evaluation8_frequency_band_details.csv").open(newline="") as stream:
        details8 = list(csv.DictReader(stream))
    assert len(details8) == 1 and details8[0]["method"] == "proposed"
    assert float(details8[0]["multilabel_f1"]) == 1.0
    for bad_details in (strict_eval_dir / "evaluation6_strict_ablation_details.csv",
                        synthetic / "evaluation6_pattern_set_details_by_method.csv"):
        bad_args = list(eval8_args)
        bad_args[bad_args.index("--evaluation6-details") + 1] = str(bad_details)
        with patch.object(sys, "argv", bad_args), patch.object(eval8, "load_details", side_effect=AssertionError("aggregated invalid inputs")):
            try:
                eval8.main()
            except (ValueError, FileNotFoundError):
                pass
            else:
                raise AssertionError("Evaluation 8 accepted unverified details")
    completion6 = full_dir / "evaluation6_completion.json"
    original_receipt6 = completion6.read_text()
    original_record6 = json.loads(original_receipt6)
    for field, value in (("formal_release_sha256", "old-release"), ("model_id", "other-model"),
                         ("n_states", 999), ("completed_method_runs", []),
                         ("completed_method_runs", original_record6["completed_method_runs"] * 2),
                         ("methods", ["different-method"]), ("comparison", "strict")):
        bad = json.loads(original_receipt6)
        bad[field] = value
        completion6.write_text(json.dumps(bad))
        with patch.object(sys, "argv", eval8_args), patch.object(eval8, "load_details", side_effect=AssertionError("aggregated invalid inputs")):
            try:
                eval8.main()
            except ValueError:
                pass
            else:
                raise AssertionError(f"Evaluation 8 accepted invalid {field}")
        completion6.write_text(original_receipt6)
    details6 = full_dir / "evaluation6_pattern_set_details_by_method.csv"
    original_details6 = details6.read_bytes()
    details6.write_bytes(original_details6 + b"modified")
    with patch.object(sys, "argv", eval8_args), patch.object(eval8, "load_details", side_effect=AssertionError("aggregated invalid inputs")):
        try:
            eval8.main()
        except ValueError:
            pass
        else:
            raise AssertionError("Evaluation 8 accepted changed details")
    details6.write_bytes(original_details6)
    completion6.rename(completion6.with_suffix(".held"))
    with patch.object(sys, "argv", eval8_args), patch.object(eval8, "load_details", side_effect=AssertionError("aggregated invalid inputs")):
        try:
            eval8.main()
        except FileNotFoundError:
            pass
        else:
            raise AssertionError("Evaluation 8 accepted missing completion")
    completion6.with_suffix(".held").rename(completion6)
    # The 154-day scope consumes its own formal generation, not Evaluation 6 details.
    from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import prepare_154_inputs
    net154 = current_model_output_root() / namespace / "inputs154"
    source154 = synthetic / "labeled154.txt"
    shutil.copyfile(raw_log, source154)
    prepare_154_inputs(source154, sensor_map, net154, manifest, release)
    series154 = net154 / "state_series.csv"
    patterns154 = current_model_results_root() / namespace / "aruba_individual_2_0_154days"
    with patch.object(pattern_extractor, "call_llm", return_value=(morning_response, "mock", {}, 0.01)):
        pattern_extractor.main(days=154, input_modes_dir=net154, output_dir=patterns154,
                               runs=1, n_states=2, hamming_threshold=0,
                               dataset_name="aruba_individual", expected_model_id="us.openai.gpt-5.6-sol")
    eval154 = current_model_results_root() / namespace / "evaluation8_154"
    args154 = ["eval8", "--analysis-scope", "proposed_154days", "--best-condition-manifest", str(manifest),
               "--patterns-proposed", str(patterns154 / "llm_sequences_modes_2_0_154days_1.json"),
               "--state-series", str(series154), "--labeled-casas", str(source154), "--runs", "1",
               "--n-states", "2", "--hamming-threshold", "0", "--output-dir", str(eval154)]
    with patch.object(sys, "argv", args154):
        eval8.main()
    assert json.loads((eval154 / "evaluation8_summary.json").read_text())["runs_evaluated"] == [1]
    # Changing the state definitions, series, mapping source, or STN is rejected
    # before scoring, even if state IDs still look the same.
    for path in (net154 / "states.txt", series154, sensor_map, net154 / "state_transition_Morning.json", net154 / "input_preparation_154.json"):
        original = path.read_bytes()
        modified = original.replace(b"\t0", b"\t1", 1) if path.name == "states.txt" else original + b"\n"
        assert modified != original
        path.write_bytes(modified)
        try:
            with patch.object(sys, "argv", args154), patch.object(eval8, "evaluate_proposed_154days", side_effect=AssertionError("scored changed input")):
                try:
                    eval8.main()
                except ValueError:
                    pass
                else:
                    raise AssertionError(f"changed 154-day input accepted: {path}")
        finally:
            path.write_bytes(original)
    different_series = synthetic / "different_series.csv"
    shutil.copyfile(series154, different_series)
    changed_args = list(args154)
    changed_args[changed_args.index("--state-series") + 1] = str(different_series)
    with patch.object(sys, "argv", changed_args):
        try:
            eval8.main()
        except ValueError:
            pass
        else:
            raise AssertionError("different state series accepted")
    eval5_root = current_model_results_root() / namespace / "evaluation5"
    eval5_baselines = current_model_output_root() / namespace / "evaluation5_baselines"
    eval5_args = ["eval5", "--best-condition-manifest", str(manifest), "--labeled-casas", str(source154),
                  "--state-series", str(series154), "--state-definition", str(net154 / "states.txt"),
                  "--patterns-proposed", str(patterns154 / "llm_sequences_modes_2_0_154days_1.json"),
                  "--runs", "1", "--output-dir", str(eval5_root)]
    for flag in ("frequency", "rule-light", "rule-medium", "rule-strong"):
        eval5_args += ["--patterns-" + flag, str(eval5_baselines / (flag + ".csv"))]
    with patch.object(sys, "argv", eval5_args):
        eval5.main()
    assert (eval5_root / "evaluation5_summary.json").exists()
    bad_eval5_args = list(eval5_args)
    bad_eval5_args[bad_eval5_args.index("--state-series") + 1] = str(different_series)
    with patch.object(sys, "argv", bad_eval5_args):
        try:
            eval5.main()
        except ValueError:
            pass
        else:
            raise AssertionError("Evaluation 5 accepted a mismatched series")
    upstream_summary = evaluation_dir / "evaluation7_summary.json"
    original_summary = upstream_summary.read_bytes()
    upstream_summary.write_bytes(original_summary + b"changed")
    try:
        with patch.object(sys, "argv", full_args):
            eval6.main()
    except ValueError:
        pass
    else:
        raise AssertionError("Full accepted modified Evaluation 7 outputs")
    try:
        with patch.object(sys, "argv", strict_args), patch.object(strict_generate, "call_llm", side_effect=AssertionError("unexpected LLM call")):
            strict_generate.main()
    except ValueError:
        pass
    else:
        raise AssertionError("Strict accepted modified Evaluation 7 outputs")
    upstream_summary.write_bytes(original_summary)
    snapshot = synthetic / "2026-09-01_2026-09-05"
    snapshot.mkdir()
    home_rows = []
    for day in range(1, 5):
        date = f"2026-09-{day:02d}"
        home_rows.extend([[date, "08:00:00.000000", "M001", "ON"],
                          [date, "08:10:00.000000", "D001", "OPEN"],
                          [date, "08:20:00.000000", "M001", "OFF"],
                          [date, "08:30:00.000000", "D001", "CLOSE"]])
    with (snapshot / "events.csv").open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(home_rows)
    (snapshot / "manifest.json").write_text(json.dumps({
        "schema_version": 1, "format": "casas_csv", "columns": ["date", "time", "sensor", "value"],
        "header": False, "timezone": "Asia/Tokyo",
        "source": {"system": "switchbot_logger", "firestore_project_id": "fixture",
                   "raw_collection": "raw_events", "control_collection": "control_events",
                   "start": "2026-09-01T00:00:00+09:00", "end_exclusive": "2026-09-05T00:00:00+09:00"},
        "conversion_report": {"output_events": len(home_rows), "duplicate_events_removed": 0}}))
    home_output = synthetic / "home_output"
    original_table = table.read_bytes()
    altered_table = original_table.replace(b"\t0", b"\t1", 1)
    assert altered_table != original_table
    table.write_bytes(altered_table)
    try:
        assert eval10.main(["--snapshot", str(snapshot), "--stage", "prepare",
                            "--eval7-best-condition-manifest", str(manifest),
                            "--output-dir", str(home_output)]) == 2
        assert not home_output.exists()
    finally:
        table.write_bytes(original_table)
    assert eval10.main(["--snapshot", str(snapshot), "--stage", "prepare",
                        "--eval7-best-condition-manifest", str(manifest),
                        "--output-dir", str(home_output)]) == 0
    preparation = json.loads((home_output / "preparation.json").read_text())
    assert (preparation["parameters"]["n_states"], preparation["parameters"]["hamming_threshold"]) == (2, 0)
    print("OFFLINE_INTEGRATION_PASSED", flush=True)


class OfflinePipelineIntegrationTests(unittest.TestCase):
    def test_synthetic_sensor_to_evaluation10(self):
        source_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(prefix="evaluation7-offline-") as temp:
            sandbox = Path(temp)
            repo = sandbox / "repo"
            repo.mkdir()
            for name in source_paths(source_root):
                source = source_root / name
                target = repo / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
            protocol = json.loads((repo / "configs/regeneration_protocol_20261030.json").read_text())
            protocol["protocol_id"] = "offline_integration"
            protocol["run_ids"] = [1]
            protocol["aruba"]["n_states"] = [2]
            protocol["aruba"]["hamming_thresholds"] = [0]
            (repo / "configs/test_protocol.json").write_text(json.dumps(protocol))
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=Fixture", "-c",
                            "user.email=fixture@example.invalid", "commit", "-qm", "fixture"], check=True)
            net_guard = sandbox / "guard"
            net_guard.mkdir()
            (net_guard / "sitecustomize.py").write_text(
                "import socket\n"
                "_connect = socket.socket.connect\n"
                "_connect_ex = socket.socket.connect_ex\n"
                "_sendto = socket.socket.sendto\n"
                "def blocked(self, address):\n"
                " if self.family in (socket.AF_INET, socket.AF_INET6): raise RuntimeError('external network blocked')\n"
                " return _connect(self, address)\n"
                "def blocked_ex(self, address):\n"
                " if self.family in (socket.AF_INET, socket.AF_INET6): raise RuntimeError('external network blocked')\n"
                " return _connect_ex(self, address)\n"
                "def blocked_sendto(self, *args):\n"
                " if self.family in (socket.AF_INET, socket.AF_INET6): raise RuntimeError('external network blocked')\n"
                " return _sendto(self, *args)\n"
                "socket.socket.connect = blocked\n"
                "socket.socket.connect_ex = blocked_ex\n"
                "socket.socket.sendto = blocked_sendto\n"
                "def blocked_dns(*args, **kwargs): raise RuntimeError('external network blocked')\n"
                "socket.getaddrinfo = blocked_dns\n"
            )
            env = os.environ.copy()
            env.update(PYTHONPATH=os.pathsep.join((str(net_guard), str(repo), str(repo / "tests"))),
                       PYTHONDONTWRITEBYTECODE="1", AWS_EC2_METADATA_DISABLED="true")
            for name in ("BPM_ALLOW_EXTERNAL_API", "BPM_GENERATION_RELEASE", "AWS_DEFAULT_REGION",
                         "BEDROCK_MAX_TOKENS", "BEDROCK_MAX_ATTEMPTS"):
                env.pop(name, None)
            command = [sys.executable, "-c",
                       "from test_evaluation7_pipeline import run_worker; import sys; run_worker(sys.argv[1])",
                       str(repo)]
            result = subprocess.run(command, cwd=repo, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout[-6000:] + "\n" + result.stderr[-6000:])
            self.assertIn("OFFLINE_INTEGRATION_PASSED", result.stdout)


if __name__ == "__main__":
    unittest.main()
