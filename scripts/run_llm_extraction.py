#!/usr/bin/env python3
"""Run LLM pattern extraction for the proposed method."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.behavior_pattern_mining.llm import pattern_extractor
from src.behavior_pattern_mining.data.sensor_representation import (
    DEFAULT_SENSOR_REPRESENTATION,
    SENSOR_REPRESENTATIONS,
    artifact_dataset_name,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run LLM pattern extraction for the proposed method"
    )
    parser.add_argument(
        "--days",
        type=int,
        default=None,
        help="Number of days used to choose picture/input and output directories",
    )
    run_group = parser.add_mutually_exclusive_group()
    run_group.add_argument(
        "--runs",
        type=int,
        default=None,
        help="Number of LLM runs to generate. Defaults to configs/default.yaml llm.runs_default.",
    )
    run_group.add_argument(
        "--run-ids",
        type=int,
        nargs="+",
        default=None,
        help="Explicit run IDs to generate, e.g. 2 3 4. Cannot be combined with --runs.",
    )
    parser.add_argument(
        "--n-states",
        type=int,
        default=None,
        help="Number of representative states K used in the input/output directory suffix.",
    )
    parser.add_argument(
        "--hamming-threshold",
        type=int,
        default=None,
        help="Hamming distance threshold used in the input/output directory suffix.",
    )
    parser.add_argument(
        "--sensor-representation",
        choices=SENSOR_REPRESENTATIONS,
        default=DEFAULT_SENSOR_REPRESENTATION,
        help="Aruba feature representation used to select namespaced network and output artifacts.",
    )
    parser.add_argument(
        "--estimate-cost",
        action="store_true",
        help="Estimate Bedrock tokens and USD cost without running model inference.",
    )
    parser.add_argument("--expected-model-id",default=None,help="Reject an unexpected resolved runtime before any API call or output write.")
    parser.add_argument("--input-modes-dir", type=Path, default=None,
                        help="Explicit audited STN directory; allows regeneration without overwriting picture/ artifacts.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help=(
            "Explicit LLM artifact directory. By default it is selected from the active "
            "model as results/<model>/<dataset>_<K>_<h>_<days>days."
        ),
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    pattern_extractor.main(
        days=args.days,
        runs=args.runs,
        run_ids=args.run_ids,
        n_states=args.n_states,
        hamming_threshold=args.hamming_threshold,
        dataset_name=artifact_dataset_name("aruba", args.sensor_representation),
        estimate_cost=args.estimate_cost,
        output_dir=args.output_dir,
        input_modes_dir=args.input_modes_dir,
        expected_model_id=args.expected_model_id,
    )
