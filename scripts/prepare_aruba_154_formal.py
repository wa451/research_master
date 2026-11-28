#!/usr/bin/env python3
"""Prepare a new 154-day network and scoring series without API calls."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.behavior_pattern_mining.evaluation.aruba_formal_inputs import prepare_154_inputs
from src.behavior_pattern_mining.generation_release import active_release


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--sensor-map", required=True, type=Path)
    parser.add_argument("--best-condition-manifest", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    release = active_release()
    if not release:
        raise ValueError("formal release is required")
    if release["payload"]["protocol"]["protocol_id"] not in args.output_dir.resolve().parts:
        raise ValueError("prepared output must use release namespace")
    prepare_154_inputs(args.source, args.sensor_map, args.output_dir, args.best_condition_manifest, release)


if __name__ == "__main__":
    main()
