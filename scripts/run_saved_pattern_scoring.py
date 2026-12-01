#!/usr/bin/env python3
"""Run an allowlisted scorer in a separate offline Python process."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.offline_scoring_guard import install

SCORERS = {
    "5": ("evaluate_adl_correspondence.py", "--output-dir"),
    "6-full": ("evaluate_6_compare_adl_interpretation_set.py", "--output-dir"),
    "6-strict": ("evaluate_6_strict_ablation.py", "--output-dir"),
    "7": ("evaluate_7_parameter_sensitivity_adl_interpretation.py", "--output-dir"),
    "8": ("evaluate_8_frequency_stratified_adl_consistency.py", "--output-dir"),
    "9": ("evaluate_9_saved_patterns.py", "--output-dir"),
    "10": ("evaluate_10_formal_generation.py", "--results"),
}


def command(python, repository, evaluation, release, destination, arguments):
    return [python, "-I", "-B", "-u", str(repository / "scripts/run_saved_pattern_scoring.py"),
            evaluation, str(release), str(destination), *arguments]


def digest_inventory(inventory):
    import hashlib

    return hashlib.sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest()


def input_inventory(roots):
    from src.behavior_pattern_mining.generation_release import sha256

    files = {}
    for root in roots:
        for path in (root, *root.rglob("*")) if root.is_dir() else (root,):
            if path.is_symlink():
                files[str(path)] = {"link": os.readlink(path),
                                    "sha256": sha256(path) if path.is_file() else None}
            elif path.is_file():
                files[str(path)] = {"sha256": sha256(path)}
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evaluation", choices=SCORERS)
    parser.add_argument("release", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    release = args.release.resolve()
    destination = args.destination.resolve()
    result_root = (ROOT / "results").resolve()
    if result_root not in destination.parents or destination.exists():
        raise ValueError("Choose a fresh destination under the repository results directory")
    script, output_flag = SCORERS[args.evaluation]
    number = args.evaluation.split("-")[0]
    if any(output_flag.startswith(value.split("=")[0]) for value in args.arguments if value.startswith("--")):
        raise ValueError("Pass the output destination only as a positional argument")
    frozen_source = release / "source"
    from src.behavior_pattern_mining.generation_release import check_release
    record = check_release(release / "freeze_manifest.json", frozen_source)
    protocol = record["payload"]["protocol"]
    if release.name != record["sha256"]:
        raise ValueError("Release directory ID does not match its frozen record")
    if args.evaluation == "7":
        from src.behavior_pattern_mining.evaluation.evaluation7_formal import MODEL_PROTOCOLS
        if (protocol.get("release_scope") != "evaluation7_generation"
                or protocol["protocol_id"] not in {value[0] for value in MODEL_PROTOCOLS.values()}):
            raise ValueError("Evaluation 7 requires its own generation release")
        if args.arguments:
            raise ValueError("Evaluation 7 takes its fixed grid from the release")
    elif args.evaluation == "9":
        if not protocol.get("hestia") or protocol["protocol_id"] != "hestia_k15_h0_20261130":
            raise ValueError("Evaluation 9 requires the frozen Hestia duration release")
    else:
        protocols = {"downstream_gpt62_sol_v1", f"evaluation{number}_opus55_v1"}
        if args.evaluation == "5":
            baseline_parser = argparse.ArgumentParser(add_help=False)
            baseline_parser.add_argument("--baseline-manifest", type=Path)
            baseline_parser.add_argument("--equivalent-evaluation5-release", type=Path)
            eval5_request, _ = baseline_parser.parse_known_args(args.arguments)
            if eval5_request.equivalent_evaluation5_release is not None:
                protocols = {"evaluation8_opus55_v1"}
        if protocol.get("release_scope") != "downstream_generation" or protocol["protocol_id"] not in protocols:
            raise ValueError("Release does not belong to this evaluation")
    from app.evaluation7_selection import RELEASE_PATH
    for key in list(os.environ):
        if key.startswith(("BPM_", "BEDROCK_", "PYTHON")):
            del os.environ[key]
    os.environ.update(BPM_GENERATION_RELEASE=str(release / "freeze_manifest.json"),
                      BPM_SELECTION_RELEASE=str(ROOT / RELEASE_PATH / "freeze_manifest.json"),
                      LLM_PROVIDER="bedrock", BEDROCK_MODEL_ID=protocol["models"][0],
                      AWS_REGION="us-east-2", BEDROCK_MAX_TOKENS="8192", BPM_ALLOW_EXTERNAL_API="0")
    if args.evaluation == "9":
        model_parser = argparse.ArgumentParser(add_help=False)
        model_parser.add_argument("--model-id", choices=protocol["models"], required=True)
        model_parser.add_argument("--method", choices=("llm", "both"), default="llm")
        model_parser.add_argument("--frequency-root", type=Path)
        hestia_request = model_parser.parse_args(args.arguments)
        model = hestia_request.model_id
        os.environ["BEDROCK_MODEL_ID"] = model
    else:
        model = protocol["models"][0]
    # The destination also contains any library caches created during scoring.
    destination.mkdir(parents=True, exist_ok=False)
    # Matplotlib discovers local system fonts through fontconfig on first import.
    # Initialize that library before blocking child processes and importing any scorer.
    os.environ["MPLBACKEND"] = "Agg"
    with tempfile.TemporaryDirectory(dir=destination) as cache:
        os.environ["MPLCONFIGDIR"] = cache
        import matplotlib.pyplot  # noqa: F401
    os.environ["MPLCONFIGDIR"] = str(destination)
    os.environ["TMPDIR"] = str(destination)
    install(destination)
    protected = [release / "freeze_manifest.json", release / protocol["protocol_id"]]
    paths = {"--inputs", "--verification", "--generated", "--state-series", "--labeled-casas",
             "--best-condition-manifest", "--state-definition", "--baseline-cache-dir", "--saved-strict-dir",
             "--patterns-frequency", "--patterns-rule-light", "--patterns-rule-medium", "--patterns-rule-strong"}
    for flag, value in zip(args.arguments, args.arguments[1:]):
        if flag in paths:
            protected.append(Path(value).absolute())
    if args.evaluation == "5":
        if eval5_request.baseline_manifest is not None:
            protected.append(eval5_request.baseline_manifest.absolute().parent)
        if eval5_request.equivalent_evaluation5_release is not None:
            equivalent = eval5_request.equivalent_evaluation5_release.resolve()
            protected.extend([equivalent / "freeze_manifest.json", equivalent / "evaluation5_opus55_v1"])
    if args.evaluation == "9" and hestia_request.frequency_root is not None:
        protected.append(hestia_request.frequency_root.absolute())
    if args.evaluation == "6-full":
        for flag, value in zip(args.arguments, args.arguments[1:]):
            if flag in {"--patterns-proposed", "--patterns-direct"}:
                protected.append(Path(value).absolute().parent)
    before = input_inventory(protected)
    source = frozen_source if args.evaluation == "8" else ROOT
    if source == ROOT:
        from src.behavior_pattern_mining import generation_release
        spec = importlib.util.spec_from_file_location(
            "_scoring_generation_snapshot", frozen_source / "src/behavior_pattern_mining/generation_release.py")
        frozen_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(frozen_module)
        checked_runtime_configs = set()

        def active_scoring_release(config=None):
            # The frozen source is checked before and after the run. Reuse
            # runtime checks for the identical configuration in every cell.
            if config is not None:
                key = tuple(getattr(config, name, None) for name in
                            ("provider", "model_name", "temperature", "region_name", "max_tokens"))
                if key not in checked_runtime_configs:
                    frozen_module.active_release(config)
                    checked_runtime_configs.add(key)
            return record

        generation_release.active_release = active_scoring_release
    else:
        # Start with a clean module cache for the frozen scorer.
        for name in tuple(sys.modules):
            if name == "src" or name.startswith("src."):
                del sys.modules[name]
        sys.path.insert(0, str(source))
    if args.evaluation == "9":
        sys.path.insert(0, str(ROOT / "Hestia/src"))
    path = source / "scripts" / script
    if args.evaluation == "7":
        from src.behavior_pattern_mining.evaluation.evaluation7_formal import data_root, verify_release, verify_saved
        from scripts.run_evaluation7_formal_scoring import command as grid_command
        from src.behavior_pattern_mining.generation_release import read_json

        status = read_json(release / "batch_status.json")
        if (status.get("release") != record["sha256"] or status.get("model") != protocol["models"][0]
                or status.get("generation_complete") is not True
                or status.get("processing_complete") is not True or status.get("failures")):
            raise ValueError("Evaluation 7 needs all 560 completed saved requests")
        from src.behavior_pattern_mining.evaluation.evaluation7_formal import MODEL, ORIGIN_SHA
        if record["sha256"] == ORIGIN_SHA and protocol["models"] == [MODEL]:
            # This first Sol release predates input reuse. Its authoritative
            # completion record already binds the entire scoring input grid.
            from app.evaluation7_selection import MANIFEST_PATH
            from src.behavior_pattern_mining.evaluation.evaluation7_completion import validate_completion
            validate_completion(ROOT / MANIFEST_PATH, record)
            verified = record
        else:
            verified, plan = verify_release(release)
            verify_saved(release, verified, plan)
        base = data_root(release, verified)
        values = grid_command(release, verified, base / "results", base / "inputs", destination, saved=True)
        sys.argv = [str(path), *values[5:], "--saved-grid"]
    else:
        sys.argv = [str(path), *args.arguments, output_flag, str(destination)]
    if args.evaluation == "5":
        sys.argv.append("--saved-baselines-only")
    if args.evaluation == "6-full" and "--saved-proposed-release" not in args.arguments:
        raise ValueError("Specify --saved-proposed-release for the Full pair")
    if args.evaluation == "6-strict" and "--saved-strict-dir" not in args.arguments:
        raise ValueError("Specify --saved-strict-dir to score the saved Strict pair")
    try:
        runpy.run_path(str(path), run_name="__main__")
    except SystemExit as exit_status:
        if exit_status.code not in (0, None):
            raise
    after = input_inventory(protected)
    if before != after:
        raise ValueError("Saved scoring inputs changed during evaluation")
    check_release(release / "freeze_manifest.json", frozen_source)
    if args.evaluation in {"6-full", "6-strict"}:
        summary_name = ("evaluation6_comparison_summary.json" if args.evaluation == "6-full"
                        else "evaluation6_strict_ablation_summary.json")
        window = json.loads((destination / summary_name).read_text(encoding="utf-8"))
        reference = window.get("scoring_end_policy") == "calendar-reference"
    else:
        reference = (args.evaluation == "7" and
                model != protocol["aruba"]["selection_model"])
    receipt = {"evaluation": args.evaluation, "release": record["sha256"], "model": model,
               "interpretation_status": "reference" if reference else "verified_scoring",
               "scope": ("llm_only" if hestia_request.method == "llm" else "llm_and_frequency")
               if args.evaluation == "9" else args.evaluation,
               "arguments": sys.argv[1:], "protected_input_files": len(before),
               "protected_inventory_sha256": digest_inventory(before), "changed_input_files": 0,
               "scorer_sha256": generation_release.sha256(path) if source == ROOT
               else record["payload"]["files"][str(path.relative_to(source))]}
    with (destination / "offline_scoring_receipt.json").open("x", encoding="utf-8") as output:
        json.dump(receipt, output, ensure_ascii=False, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
