"""Raw H-1 metadata stays intact when the release chooses analysis K/h."""
import copy
import json
from pathlib import Path

import pytest

from smart_home_sim.experiments.h1_source import analysis_plan_from_h1
from smart_home_sim.experiments.plan import load_plan

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('k', [10, 15])
def test_release_analysis_condition_does_not_change_raw_plan(k):
    raw = load_plan(ROOT / 'Hestia/examples/experiments/noise_free_duration.yaml').model_copy(update={'n_states': 10, 'hamming_threshold': 2})
    before = raw.model_dump(mode='json')
    protocol = json.loads((ROOT / 'configs/hestia_opus_20261130.json').read_text())
    policy = protocol['hestia']
    policy['n_states'], policy['hamming_threshold'] = k, 0
    release = {'payload': {'protocol': protocol}}
    target = analysis_plan_from_h1(raw, release)
    assert (target.n_states, target.hamming_threshold) == (k, 0)
    assert raw.model_dump(mode='json') == before
    expected = copy.deepcopy(before)
    expected.update(n_states=k, hamming_threshold=0)
    assert target.model_dump(mode='json') == expected


def test_other_condition_changes_remain_rejected():
    raw = load_plan(ROOT / 'Hestia/examples/experiments/noise_free_duration.yaml')
    protocol = json.loads((ROOT / 'configs/hestia_opus_20261130.json').read_text())
    altered = raw.model_copy(update={'smoothing_window_sec': 0})
    with pytest.raises(ValueError, match='smoothing_window_sec'):
        analysis_plan_from_h1(altered, {'payload': {'protocol': protocol}})


def test_new_release_binds_verified_evaluation7_condition():
    protocol = json.loads((ROOT / 'configs/hestia_k15_h0_20261130.json').read_text())
    policy = protocol['hestia']
    assert (policy['n_states'], policy['hamming_threshold']) == (15, 0)
    assert policy['selection_release_sha256'] == 'd243a2b55c528bf367c8b356c97330deb72a4f3c439ad4f48abf88f43cc16806'
    assert policy['selection_manifest_sha256'] == '7a68a04f2e6c2bafb8e7dde40eae8285019be4c999be9559ac0ee747ebe5e952'
