#!/usr/bin/env python3
"""Freeze or verify generation sources and environment without importing LLM clients."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.behavior_pattern_mining.generation_release import check_release, freeze


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "check"))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--protocol", type=Path,
                        default=ROOT / "configs/regeneration_protocol_20261030.json")
    args = parser.parse_args()
    result = (freeze(ROOT, args.protocol, args.manifest) if args.action == "freeze"
              else check_release(args.manifest, ROOT))
    print(f"{args.action}: {result['sha256']} (no API call, no pattern generation)")


if __name__ == "__main__":
    main()
