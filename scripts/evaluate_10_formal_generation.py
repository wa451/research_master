#!/usr/bin/env python3
"""Evaluate only validated, completed SwitchBot formal-generation outputs."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.behavior_pattern_mining.evaluation.evaluation10_switchbot import evaluate
from src.behavior_pattern_mining.evaluation.evaluation7_formal import runtime_config, exclusive_lock
from src.behavior_pattern_mining.evaluation.switchbot_formal_inputs import verify
from src.behavior_pattern_mining.generation_release import active_release, read_json
from src.behavior_pattern_mining.llm.parallel_generation import verify_proposed_outputs
from src.behavior_pattern_mining.llm.pattern_extractor import output_path_for_run


def validate(inputs: Path, verification: Path, generated: Path, release: dict) -> list[Path]:
    inputs, verification, generated = (p.resolve() for p in (inputs, verification, generated))
    if release['payload']['protocol']['protocol_id'] not in generated.parts:
        raise ValueError('generation directory is outside the formal release namespace')
    subprocess.run([sys.executable, '-I', '-B', str(ROOT / 'scripts/run_switchbot_generation.py'),
                    '--inputs', str(inputs), '--verification', str(verification), '--results', str(generated),
                    '--stage', 'dry-run'], check=True, capture_output=True, text=True)
    prep = verify(inputs, verification, release)
    status = read_json(generated / 'generation_status.json')
    if not (status.get('processing_complete') is True and status.get('generation_complete') is True
            and not status.get('failures')):
        raise ValueError('formal generation is incomplete or contains failures')
    params, days = prep['parameters'], prep['split']['train_days']
    paths = [output_path_for_run(generated, run, days, params['n_states'], params['hamming_threshold'])
             for run in release['payload']['protocol']['run_ids']]
    if len(paths) != 5 or any(not path.is_file() for path in paths):
        raise ValueError('five complete formal run files are required')
    verify_proposed_outputs(generated, inputs / 'network', release,
        runtime_config(release['payload']['protocol']), days=days,
        n_states=params['n_states'], h=params['hamming_threshold'])
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('inputs', 'verification', 'generated', 'results'):
        parser.add_argument('--' + key, type=Path, required=True)
    parser.add_argument('--method', choices=('llm', 'both', 'frequency'), default='llm')
    args = parser.parse_args()
    release = active_release()
    if not release or release['payload']['protocol'].get('release_scope') != 'downstream_generation':
        raise ValueError('frozen downstream release required')
    with exclusive_lock(args.generated.resolve().parent / 'generation.lock'):
        paths = validate(args.inputs, args.verification, args.generated, release)
        evaluate(output_dir=args.inputs.resolve(), results_dir=args.results.resolve(), method=args.method,
                 runs=5, llm_run_paths=paths)
    print('Evaluation 10 completed using verified formal runs')


if __name__ == '__main__':
    main()
