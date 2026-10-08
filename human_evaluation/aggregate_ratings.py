#!/usr/bin/env python3
"""Validate actual human CSV ratings and aggregate them offline."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.behavior_pattern_mining.evaluation.human import aggregate_package


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--items", type=Path, required=True)
    parser.add_argument("--ratings", type=Path, nargs="+", required=True)
    parser.add_argument("--rater-ids", nargs="+", help="optional planned roster, including wholly missing raters")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    aggregate_package(args.items, args.ratings, args.output_dir, args.rater_ids)
    print("Validated human ratings aggregated. No missing/Cannot judge value was imputed.")


if __name__ == "__main__":
    main()
