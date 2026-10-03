#!/usr/bin/env python3
"""Script-directory entry point for the offline result summarizer."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.behavior_pattern_mining.evaluation.result_summary.cli import main

if __name__ == '__main__':
    raise SystemExit(main())
