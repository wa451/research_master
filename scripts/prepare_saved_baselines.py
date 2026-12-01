#!/usr/bin/env python3
"""Prepare deterministic baselines from frozen inputs without running a scorer."""
import argparse
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.offline_scoring_guard import install
from src.behavior_pattern_mining import generation_release


def prepare_aruba(release, preparation_directory, destination):
    import json

    from scripts import evaluate_adl_correspondence as scorer
    from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import verify_154_inputs

    preparation = verify_154_inputs(preparation_directory, release)
    args = scorer.parse_args([
        "--state-series", preparation["state_series"],
        "--labeled-casas", preparation["source"],
        "--state-definition", preparation["state_table"],
        "--enable-fp-growth-baseline",
    ])
    scorer.use_shared_baseline_directory(args, destination)
    _, _, states, (train_period, _) = scorer.load_evaluation5_data(args)
    train_states = scorer.clip_state_intervals(states, *train_period)
    paths = scorer.method_paths_from_args(args)
    for note in scorer.ensure_baseline_pattern_files(
        paths, train_states, scorer.FREQUENCY_MIN_SEQUENCE_LENGTH,
        scorer.FREQUENCY_MAX_SEQUENCE_LENGTH, scorer.FREQUENCY_TOP_K,
    ):
        print(note)
    for note in scorer.load_or_build_fp_growth_baselines(args, train_states, train_period)[1]:
        print(note)
    for note in scorer.load_or_build_transition_baseline(args, train_states, train_period)[1]:
        print(note)
    paths.pop("proposed")
    for method in scorer.FP_GROWTH_METHODS:
        paths[method] = scorer.baseline_cache_path(args, method, "fp_growth", train_period)
    method = scorer.TRANSITION_METHOD
    paths[method] = scorer.baseline_cache_path(args, method, method, train_period)
    if verify_154_inputs(preparation_directory, release) != preparation:
        raise ValueError("Aruba preparation changed during baseline extraction")
    manifest = {
        "schema_version": 1,
        "creation_release": release["sha256"],
        "creation_preparation_sha256": generation_release.sha256(preparation_directory / "input_preparation_154.json"),
        "contract": scorer.baseline_input_contract(args, preparation, train_period),
        "outputs": {method: {"path": str(path.relative_to(destination)), "sha256": generation_release.sha256(path)}
                    for method, path in paths.items()},
    }
    with (destination / "baseline_manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    print(f"Saved {len(paths)} baselines to {destination}")


def prepare_hestia(release, directory, destination):
    sys.path.insert(0, str(ROOT / "Hestia/src"))
    from smart_home_sim.experiments.artifacts import file_hash, write_json
    from smart_home_sim.experiments.evaluation import expected_frequency_baseline
    from scripts.evaluate_9_saved_patterns import prepared_grid

    inputs = directory / "inputs"
    runs = prepared_grid(inputs, release)
    for _, run in runs:
        prepared = run / "prepared.json"
        before = file_hash(prepared)
        payload = expected_frequency_baseline(run)
        if file_hash(prepared) != before:
            raise ValueError(f"Hestia preparation changed: {run}")
        prediction = destination / run.relative_to(inputs) / "predictions/frequency.json"
        write_json(prediction, payload)
        write_json(prediction.with_name("frequency_completion.json"), {
            "formal_release_sha256": release["sha256"],
            "prepared_sha256": before,
            "output_sha256": file_hash(prediction),
        })
    print(f"Saved {len(runs)} frequency baselines to {destination}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evaluation", choices=("5", "9"))
    parser.add_argument("release", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--preparation", type=Path, help="Evaluation 5 frozen 154-day input directory")
    args = parser.parse_args()
    release = args.release.resolve()
    destination = args.destination.resolve()
    if (ROOT / "results").resolve() not in destination.parents or destination.exists():
        parser.error("Choose a fresh destination under results/")
    freeze = release / "freeze_manifest.json"
    record = generation_release.check_release(freeze, release / "source")
    protocol = record["payload"]["protocol"]
    protocols = {"5": {"downstream_gpt62_sol_v1", "evaluation5_opus55_v1"},
                 "9": {"hestia_k15_h0_20261130"}}
    if release.name != record["sha256"] or protocol["protocol_id"] not in protocols[args.evaluation]:
        parser.error("The release must match the evaluation's frozen protocol")
    if (args.evaluation == "5") != (args.preparation is not None):
        parser.error("--preparation is required only for Evaluation 5")
    os.environ["BPM_GENERATION_RELEASE"] = str(freeze)
    generation_release.active_release = lambda: record
    destination.mkdir(parents=True, exist_ok=False)
    if args.evaluation == "5":
        os.environ["MPLBACKEND"] = "Agg"
        with tempfile.TemporaryDirectory(dir=destination) as cache:
            os.environ["MPLCONFIGDIR"] = cache
            import matplotlib.pyplot  # noqa: F401
    install(destination)
    if args.evaluation == "5":
        prepare_aruba(record, args.preparation.resolve(), destination)
    else:
        prepare_hestia(record, release / protocol["protocol_id"], destination)


if __name__ == "__main__":
    main()
