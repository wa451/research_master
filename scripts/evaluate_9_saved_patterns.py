"""Score a complete, release-bound Hestia prediction grid."""
import argparse
from pathlib import Path

from smart_home_sim.experiments.artifacts import file_hash, read_json, select_runs, verify_files
from smart_home_sim.experiments.duration import score_duration
from smart_home_sim.experiments.research import _verify_formal_run, llm_output, verify_prepared
from src.behavior_pattern_mining.generation_release import active_release
from src.behavior_pattern_mining.llm.result_paths import result_name_for_model


def prepared_grid(inputs, release):
    protocol = release["payload"]["protocol"]
    policy = protocol["hestia"]
    prep = read_json(inputs / "preparation_status.json")
    if prep.get("release") != release["sha256"] or prep.get("complete") is not True:
        raise ValueError("Hestia preparation is incomplete or belongs to another release")
    days = policy["train_days"]
    runs = [(day, run) for day in days for run in select_runs(inputs / "windows" / f"train_{day}d")]
    relative = {str(run.relative_to(inputs)) for _, run in runs}
    per_window = policy["condition_count"] * len(policy["seeds"])
    planned = len(days) * per_window
    if (len(runs) != planned or len(relative) != planned or set(prep["completed"]) != relative
            or len(prep["completed"]) != planned
            or any(sum(day == wanted for day, _ in runs) != per_window for wanted in days)):
        raise ValueError(f"Hestia prepared grid differs from the frozen {planned}-condition plan")
    for day, run in runs:
        verify_prepared(run)
        plan = read_json(run / "run.json")["plan"]
        if (plan["train_days"], plan["n_states"], plan["hamming_threshold"], plan["llm_runs"]) != (
            day, policy["n_states"], policy["hamming_threshold"], len(protocol["run_ids"]),
        ):
            raise ValueError(f"Hestia run plan mismatch: {run}")
    return runs


def validate_grid(inputs, generated, release, model, *, include_frequency=False, frequency_root=None):
    protocol = release["payload"]["protocol"]
    runs = prepared_grid(inputs, release)
    relative = {run.relative_to(inputs) for _, run in runs}
    expected = {generated / name / "predictions/llm" / f"complete_{index}.json"
                for name in relative for index in protocol["run_ids"]}
    observed = set(generated.glob("windows/*/runs/*/*/predictions/llm/complete_*.json"))
    if expected != observed:
        raise ValueError(f"Hestia saved runs: {len(expected & observed)}/{len(expected)} complete, "
                         f"{len(observed - expected)} unexpected")
    for _, run in runs:
        relative_run = run.relative_to(inputs)
        if include_frequency:
            baseline_run = frequency_root / relative_run if frequency_root is not None else run
            frequency = baseline_run / "predictions/frequency.json"
            completion = frequency.with_name("frequency_completion.json")
            if not frequency.is_file() or not completion.is_file():
                raise FileNotFoundError(f"Saved Hestia frequency baseline is missing: {frequency}")
            if read_json(completion) != {
                "formal_release_sha256": release["sha256"],
                "prepared_sha256": file_hash(run / "prepared.json"),
                "output_sha256": file_hash(frequency),
            }:
                raise ValueError(f"Saved Hestia frequency baseline provenance mismatch: {frequency}")
        plan = read_json(run / "run.json")["plan"]
        artifact = generated / relative_run
        directory = artifact / "predictions/llm"
        if read_json(directory / "model_metadata.json").get("model_id") != model:
            raise ValueError(f"Hestia model mismatch: {artifact}")
        for index in protocol["run_ids"]:
            marker = read_json(directory / f"complete_{index}.json")
            files = marker["files"]
            output = llm_output(run, index, artifact)
            if str(output.relative_to(artifact)) not in files:
                raise ValueError(f"Hestia run output is absent from its completion record: {output}")
            verify_files(artifact, files)
            if _verify_formal_run(directory, run, index, plan, model):
                raise ValueError(f"Hestia run contains a failed generation request: {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--method", choices=("llm", "both"), default="llm")
    parser.add_argument("--frequency-root", type=Path, help="Independent saved frequency artifact directory")
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    release = active_release()
    protocol = release["payload"]["protocol"]
    if args.model_id not in protocol["models"]:
        raise ValueError("Hestia model is outside the frozen protocol")
    import os
    root = Path(os.environ["BPM_GENERATION_RELEASE"]).parent / protocol["protocol_id"]
    inputs = root / "inputs"
    generated = root / "results" / result_name_for_model(args.model_id)
    if args.frequency_root is not None and args.method != "both":
        parser.error("--frequency-root requires --method both")
    validate_grid(inputs, generated, release, args.model_id, include_frequency=args.method == "both",
                  frequency_root=args.frequency_root)
    score_duration(inputs, args.output_dir, args.method, generated,
                   diagnostics_root=args.output_dir / "diagnostics", train_days=protocol["hestia"]["train_days"],
                   frequency_root=args.frequency_root)


if __name__ == "__main__":
    main()
