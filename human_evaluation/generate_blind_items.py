#!/usr/bin/env python3
"""Sample confirmed final artifacts offline; refuse current/unconfirmed patterns."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.behavior_pattern_mining.evaluation.human import generate_package


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--sample-size", type=int, required=True)
    parser.add_argument("--seed", type=int, default=20261008)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    generate_package(args.manifest, args.output_dir, args.sample_size, args.seed)
    print("Blind package prepared offline. Distribute public/ only; keep private/ internal.")


if __name__ == "__main__":
    main()
